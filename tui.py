"""Keyboard-first Textual shell for the PTA workflow."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
from typing import Any

import config
from app_models import AttemptRecord, ProblemSetSummary, ProblemSummary, TaskItem, TaskRun
from local_store import LocalStore
from pta_client import PTAClient
from rich.syntax import Syntax
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Header, Input, OptionList, Static
from textual.widgets.option_list import Option
from workflow import WorkflowEngine


PAGE_LABELS = {
    "home": "主页",
    "sets": "题集",
    "problems": "题目",
    "queue": "队列",
    "attempts": "尝试",
    "settings": "设置",
    "diagnostics": "诊断",
}

STATUS_LABELS = {
    "pending": "待处理",
    "generating": "生成中",
    "review_ready": "待查看",
    "submitting": "提交中",
    "accepted": "已通过",
    "wrong_answer": "答案错误",
    "compile_error": "编译错误",
    "runtime_error": "运行错误",
    "time_limit": "超时",
    "format_error": "格式错误",
    "unknown": "未知",
    "retrying": "重试中",
    "paused": "已暂停",
    "failed": "失败",
    "skipped": "已跳过",
}

POLICY_LABELS = {
    "generate_only": "只生成，不提交",
    "review_required": "生成后确认",
    "auto_submit": "自动生成并提交",
}

SESSION_LABELS = {
    "missing": "未保存",
    "readable": "可用",
    "empty": "空白",
    "unreadable": "损坏",
}

SECRETS_LABELS = {
    "missing": "未配置",
    "readable": "已配置",
    "empty": "空白",
    "unreadable": "无法读取",
}

PAGE_HINTS = {
    "home": "Tab 切换焦点  Enter 打开  R 刷新题集  U 恢复任务  Q 退出",
    "sets": "↑↓ 选题集  Enter 打开题单  A 整套执行  / 搜索  R 刷新",
    "problems": "↑↓ 选题目  Space 勾选  Enter 单题建队列  A 批量建队列  / 搜索",
    "queue": "↑↓ 选题目  R 继续队列  S 提交当前题  X 跳过  F 重跑失败",
    "attempts": "↑↓ 看版本  C 代码  P 提示词  J 判题结果  D 差异  S 提交当前题",
    "settings": "↑↓ 选择  Enter 切换设置  Q 退出",
    "diagnostics": "↑↓ 浏览  R 刷新  Q 退出",
}


class KeyboardOptionList(OptionList):
    """OptionList variant that ignores mouse interaction."""

    def _block_mouse(self, event: events.Event) -> None:
        event.stop()
        prevent_default = getattr(event, "prevent_default", None)
        if callable(prevent_default):
            prevent_default()

    async def _on_click(self, event: events.Click) -> None:
        self._block_mouse(event)

    def _on_mouse_move(self, event: events.MouseMove) -> None:
        self._block_mouse(event)

    def _on_mouse_down(self, event: events.MouseDown) -> None:
        self._block_mouse(event)

    def _on_mouse_up(self, event: events.MouseUp) -> None:
        self._block_mouse(event)


class AppShell(App[None]):
    """Main Textual application."""

    ENABLE_COMMAND_PALETTE = False

    CSS = """
    Screen {
        background: #08111b;
        color: #dce7f0;
    }

    Header {
        background: #13263a;
        color: #f8fbff;
    }

    #workspace {
        layout: horizontal;
        height: 1fr;
        padding: 1;
    }

    .panel {
        border: round #29445d;
        background: #0d1723;
    }

    #nav-panel {
        width: 22;
        margin-right: 1;
    }

    #main-panel {
        width: 2fr;
        margin-right: 1;
    }

    #detail-panel {
        width: 1fr;
    }

    .panel-title {
        height: 1;
        background: #173149;
        color: #f8fbff;
        text-style: bold;
        padding: 0 1;
    }

    #filter {
        margin: 0 1 1 1;
        background: #09121b;
        color: #eff6ff;
        border: round #28445d;
    }

    KeyboardOptionList {
        height: 1fr;
        background: transparent;
        border: none;
        padding: 0 1 1 1;
    }

    KeyboardOptionList > .option-list--option {
        margin: 0 0 1 0;
        padding: 1 1;
        background: #101b29;
        color: #dce7f0;
        border: tall #21384d;
    }

    KeyboardOptionList > .option-list--option-highlighted {
        background: #18344c;
        color: #ffffff;
        border: tall #69bcff;
    }

    KeyboardOptionList > .option-list--option-disabled {
        color: #75879b;
        border: tall #1a2937;
    }

    #detail-meta {
        color: #97afc2;
        padding: 1 1 0 1;
    }

    #detail-scroll {
        height: 1fr;
        padding: 0 1 1 1;
    }

    #detail-body {
        padding: 1 0 1 0;
    }

    #message-bar {
        height: 1;
        background: #12263a;
        color: #e8f3ff;
        padding: 0 1;
    }

    #status-bar {
        height: 1;
        background: #0c1724;
        color: #9fb6c9;
        padding: 0 1;
    }

    #hint-bar {
        height: 1;
        background: #09111a;
        color: #7cc3ff;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("q", "quit", show=False),
        Binding("tab", "focus_next", show=False),
        Binding("shift+tab", "focus_previous", show=False),
        Binding("/", "focus_filter", show=False),
        Binding("escape", "leave_filter", show=False),
        Binding("r", "context_refresh", show=False),
        Binding("a", "context_primary", show=False),
        Binding("space", "toggle_mark", show=False),
        Binding("s", "submit_current", show=False),
        Binding("x", "skip_current", show=False),
        Binding("f", "rerun_failed", show=False),
        Binding("l", "confirm_login", show=False),
        Binding("c", "show_code", show=False),
        Binding("p", "show_prompt", show=False),
        Binding("j", "show_result", show=False),
        Binding("d", "show_diff", show=False),
        Binding("u", "resume_last", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.store = LocalStore()
        self.preferences = self.store.load_preferences()
        self.engine = WorkflowEngine(self.store)
        self.client: PTAClient | None = None

        self.page = "home"
        self.message = "纯键盘模式已启用。先浏览缓存题集，需要联网时再按 R。"
        self.problem_filter = ""
        self.problem_selection: set[str] = set()
        self.detail_mode = "summary"
        self.pending_action: tuple[str, object | None] | None = None
        self.login_waiting = False

        self.problem_sets = self.store.load_problem_set_cache()
        self.current_problem_set: ProblemSetSummary | None = None
        self.current_problems: list[ProblemSummary] = []
        self.current_task: TaskRun | None = self.store.latest_unfinished_task() or self.store.latest_task()
        self.current_attempts: list[AttemptRecord] = []

        self._nav_ids = list(PAGE_LABELS)
        self._main_payloads: list[object] = []
        self._main_highlight = 0

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="workspace"):
            with Vertical(id="nav-panel", classes="panel"):
                yield Static("导航", classes="panel-title")
                yield KeyboardOptionList(id="nav-list")
            with Vertical(id="main-panel", classes="panel"):
                yield Static("主页", id="view-title", classes="panel-title")
                yield Input(placeholder="按 / 聚焦搜索框", id="filter")
                yield KeyboardOptionList(id="main-list")
            with Vertical(id="detail-panel", classes="panel"):
                yield Static("详情", id="detail-title", classes="panel-title")
                yield Static("", id="detail-meta")
                with VerticalScroll(id="detail-scroll"):
                    yield Static("", id="detail-body")
        yield Static("", id="message-bar")
        yield Static("", id="status-bar")
        yield Static("", id="hint-bar")

    def on_mount(self) -> None:
        self.title = "FuckPTA"
        self.sub_title = "键盘优先 TUI"
        self._load_nav()
        self._switch_page("home")
        self.query_one("#nav-list", KeyboardOptionList).focus()

    def on_unmount(self) -> None:
        self._close_client()

    def action_quit(self) -> None:
        self._close_client()
        self.exit()

    def _close_client(self) -> None:
        if self.client is not None:
            self._quiet_call(self.client.stop)
            self.client = None

    def _load_nav(self) -> None:
        nav = self.query_one("#nav-list", KeyboardOptionList)
        nav.clear_options()
        nav.add_options([Option(self._nav_prompt(page), id=page) for page in self._nav_ids])
        nav.highlighted = self._nav_ids.index(self.page)

    def _nav_prompt(self, page: str) -> Text:
        active = page == self.page
        prompt = Text()
        prompt.append("> " if active else "  ", style="#69bcff" if active else "#506476")
        prompt.append(PAGE_LABELS[page], style="bold #f5fbff" if active else "#dce7f0")
        return prompt

    def _switch_page(self, page: str) -> None:
        previous_page = self.page
        self.page = page
        if previous_page != page:
            self._main_highlight = 0
        self._load_nav()
        self.query_one("#view-title", Static).update(PAGE_LABELS[page])
        self._sync_filter_widget()
        self._rebuild_main_list()
        self._update_detail()
        self._refresh_bars()

    def _set_message(self, message: str) -> None:
        self.message = message
        self.query_one("#message-bar", Static).update(message)
        self._refresh_bars()

    def _refresh_bars(self) -> None:
        self.query_one("#message-bar", Static).update(self.message)
        self.query_one("#status-bar", Static).update(self._status_text())
        self.query_one("#hint-bar", Static).update(self._hint_text())

    def _status_text(self) -> str:
        session = "待确认" if self.login_waiting else SESSION_LABELS.get(config.session_status(), config.session_status())
        browser = "保持可见" if self.preferences.browser_visible else "登录后隐藏"
        queue = "队列: 无"
        if self.current_task:
            counts = self.current_task.counts()
            queue = (
                f"队列: {self.current_task.status}"
                f"  成功 {counts['accepted']}"
                f"  失败 {counts['failed']}"
                f"  待处理 {counts['pending']}"
                f"  跳过 {counts['skipped']}"
            )
        return f"PTA: {session}  |  浏览器: {browser}  |  模型: {config.AI_MODEL}  |  {queue}"

    def _hint_text(self) -> str:
        if self.login_waiting:
            return "浏览器已打开。完成 PTA 登录后按 L 确认；Q 退出会一起关闭浏览器。"
        return PAGE_HINTS.get(self.page, "Tab 切换焦点  Q 退出")

    def _sync_filter_widget(self) -> None:
        widget = self.query_one("#filter", Input)
        active = self.page in {"sets", "problems", "queue", "attempts"}
        widget.disabled = not active
        widget.value = self.problem_filter if active else ""
        if self.page == "sets":
            widget.placeholder = "搜索题集：课程 / 教师 / 截止时间 / 关键词"
        elif self.page == "problems":
            widget.placeholder = "搜索题目：编号 / 标题 / 状态"
        elif self.page == "queue":
            widget.placeholder = "过滤队列：编号 / 标题 / 状态"
        elif self.page == "attempts":
            widget.placeholder = "过滤尝试：版本 / 判题结果"
        else:
            widget.placeholder = "当前页面不需要搜索"

    def _rebuild_main_list(self) -> None:
        main_list = self.query_one("#main-list", KeyboardOptionList)
        main_list.clear_options()
        self._main_payloads = []
        options: list[Option] = []

        if self.page == "home":
            home_actions = [
                ("show_sets", "查看题集", "先看缓存内容，不会立刻联网，也不会弹浏览器。"),
                ("show_queue", "查看队列", "打开当前任务或最近一次任务的执行状态。"),
                ("resume_task", "恢复任务", "继续最近一个未完成队列。"),
                ("refresh_sets", "刷新题集", "从 PTA 拉取最新题集；没有会话时会打开登录浏览器。"),
            ]
            for action_id, label, desc in home_actions:
                options.append(Option(self._two_line(label, desc), id=action_id))
                self._main_payloads.append(action_id)
        elif self.page == "sets":
            for item in self._visible_problem_sets():
                options.append(Option(self._problem_set_card(item), id=item.problem_set_id))
                self._main_payloads.append(item)
        elif self.page == "problems":
            for item in self._visible_problems():
                options.append(Option(self._problem_card(item), id=item.problem_id))
                self._main_payloads.append(item)
        elif self.page == "queue":
            for item in self._visible_task_items():
                options.append(Option(self._task_item_card(item), id=item.item_id))
                self._main_payloads.append(item)
        elif self.page == "attempts":
            self.current_attempts = self._current_item_attempts()
            for attempt in self.current_attempts:
                options.append(Option(self._attempt_card(attempt), id=attempt.attempt_id))
                self._main_payloads.append(attempt)
        elif self.page == "settings":
            for key, label, value in self._settings_rows():
                options.append(Option(self._two_line(label, value), id=key))
                self._main_payloads.append(key)
        elif self.page == "diagnostics":
            for key, label, value in self._diagnostic_rows():
                options.append(Option(self._two_line(label, value), id=key))
                self._main_payloads.append(key)

        if not options:
            options.append(Option("暂无内容", id="empty", disabled=True))
        main_list.add_options(options)
        main_list.highlighted = min(self._main_highlight, len(options) - 1)

    def _update_detail(self) -> None:
        title = self.query_one("#detail-title", Static)
        meta = self.query_one("#detail-meta", Static)
        body = self.query_one("#detail-body", Static)

        title_text = "详情"
        meta_text = ""
        renderable: Any = Text("暂无详情。", style="#97afc2")

        if self.page == "home":
            title_text = "概览"
            latest = self.store.latest_task()
            lines = Text()
            lines.append(f"AI 配置：{SECRETS_LABELS.get(config.secrets_status(), config.secrets_status())}\n", style="bold #f2f7fb")
            lines.append(f"PTA 会话：{SESSION_LABELS.get(config.session_status(), config.session_status())}\n", style="#97afc2")
            lines.append(f"浏览器模式：{'登录后隐藏' if not self.preferences.browser_visible else '保持可见'}\n", style="#97afc2")
            lines.append(f"默认策略：{POLICY_LABELS[self.preferences.submission_policy]}\n", style="#97afc2")
            lines.append(f"自动重试：{'开启' if self.preferences.auto_retry_enabled else '关闭'} / 最多 {self.preferences.max_retries} 轮\n", style="#97afc2")
            if latest:
                counts = latest.counts()
                lines.append(
                    f"\n最近任务：{latest.title}\n"
                    f"状态 {latest.status}  |  成功 {counts['accepted']}  |  失败 {counts['failed']}  |  待处理 {counts['pending']}",
                    style="#7cc3ff",
                )
            renderable = lines
        elif self.page == "sets":
            item = self._current_main_payload(ProblemSetSummary)
            if item:
                title_text = "题集详情"
                meta_text = item.name
                lines = Text()
                lines.append(f"课程：{item.course_name or '未识别'}\n", style="#97afc2")
                lines.append(f"教师：{item.teacher_name or '未识别'}\n", style="#97afc2")
                lines.append(f"截止：{item.deadline or '无'}\n", style="#97afc2")
                lines.append(
                    f"题数：{item.problem_count if item.problem_count is not None else '未知'}\n",
                    style="#97afc2",
                )
                lines.append(f"状态：{item.status or '未知'}\n\n", style="#7cc3ff")
                lines.append(item.context or "Enter 进入题集，A 直接按整套题创建队列。", style="#dce7f0")
                renderable = lines
        elif self.page == "problems":
            item = self._current_main_payload(ProblemSummary)
            if item:
                title_text = "题目详情"
                meta_text = f"{item.label}  {item.title}"
                lines = Text()
                lines.append(f"当前状态：{item.status_text or '未知'}\n", style="#97afc2")
                lines.append(f"PTA 已通过：{'是' if item.accepted else '否'}\n\n", style="#97afc2")
                lines.append("Space 勾选，Enter 建立单题队列，A 用勾选结果或整套题建批量队列。", style="#7cc3ff")
                renderable = lines
        elif self.page == "queue":
            item = self._current_queue_item()
            if item:
                title_text = "队列详情"
                meta_text = f"{item.problem.label}  {STATUS_LABELS.get(item.status, item.status)}"
                attempts = self.engine.load_attempts_for_item(self.current_task, item) if self.current_task else []
                if attempts and self.preferences.show_full_code_before_submit:
                    renderable = Syntax(attempts[-1].code[:5000], "c", theme="monokai", word_wrap=True)
                else:
                    lines = Text()
                    lines.append(f"{item.problem.title}\n", style="bold #f2f7fb")
                    lines.append(f"尝试次数：{item.attempt_count}\n", style="#97afc2")
                    lines.append(f"跳过原因：{item.skip_reason or '-'}\n", style="#97afc2")
                    lines.append(f"最后更新时间：{item.updated_at}\n", style="#97afc2")
                    if item.last_result:
                        lines.append(f"\n最近判题：{item.last_result.summary}", style="#7cc3ff")
                    else:
                        lines.append("\n最近判题：尚未提交", style="#7cc3ff")
                    renderable = lines
        elif self.page == "attempts":
            attempt = self._current_main_payload(AttemptRecord)
            if attempt:
                title_text = f"尝试 v{attempt.version}"
                meta_text = attempt.created_at
                renderable = self._attempt_renderable(attempt)
        elif self.page == "settings":
            key = self._current_main_payload(str)
            title_text = "设置说明"
            renderable = Text(self._setting_description(key), style="#dce7f0")
        elif self.page == "diagnostics":
            title_text = "诊断信息"
            logs = self.store.recent_logs(limit=20) or ["暂无日志"]
            renderable = Text("\n".join(logs), style="#dce7f0")

        title.update(title_text)
        meta.update(meta_text)
        body.update(renderable)

    def _visible_problem_sets(self) -> list[ProblemSetSummary]:
        if not self.problem_filter.strip():
            return list(self.problem_sets)
        term = self.problem_filter.lower()
        return [
            item
            for item in self.problem_sets
            if term in item.name.lower()
            or term in item.course_name.lower()
            or term in item.teacher_name.lower()
            or term in item.context.lower()
            or term in item.deadline.lower()
        ]

    def _visible_problems(self) -> list[ProblemSummary]:
        if not self.problem_filter.strip():
            return list(self.current_problems)
        term = self.problem_filter.lower()
        return [
            item
            for item in self.current_problems
            if term in item.label.lower()
            or term in item.title.lower()
            or term in item.status_text.lower()
        ]

    def _visible_task_items(self) -> list[TaskItem]:
        if not self.current_task:
            return []
        if not self.problem_filter.strip():
            return list(self.current_task.items)
        term = self.problem_filter.lower()
        return [
            item
            for item in self.current_task.items
            if term in item.problem.label.lower()
            or term in item.problem.title.lower()
            or term in STATUS_LABELS.get(item.status, item.status).lower()
        ]

    def _current_queue_item(self) -> TaskItem | None:
        if self.page == "queue":
            return self._current_main_payload(TaskItem)
        if self.current_task:
            return self.current_task.current_item()
        return None

    def _current_item_attempts(self) -> list[AttemptRecord]:
        if not self.current_task:
            return []
        item = self._current_queue_item()
        return self.engine.load_attempts_for_item(self.current_task, item)

    def _settings_rows(self) -> list[tuple[str, str, str]]:
        return [
            ("policy", "提交策略", POLICY_LABELS[self.preferences.submission_policy]),
            ("auto_retry", "失败自动重试", "开启" if self.preferences.auto_retry_enabled else "关闭"),
            ("max_retries", "最大重试轮数", str(self.preferences.max_retries)),
            ("solver_mode", "求解模式", "保守" if self.preferences.solver_mode == "conservative" else "激进"),
            ("skip_accepted", "跳过已通过题", "开启" if self.preferences.skip_accepted else "关闭"),
            ("stop_on_first_failure", "首个失败即暂停", "开启" if self.preferences.stop_on_first_failure else "关闭"),
            (
                "show_code",
                "队列页展示完整代码",
                "开启" if self.preferences.show_full_code_before_submit else "关闭",
            ),
            ("browser_visible", "登录后浏览器保持可见", "开启" if self.preferences.browser_visible else "关闭"),
        ]

    def _diagnostic_rows(self) -> list[tuple[str, str, str]]:
        paths = config.get_data_paths()
        rows = [
            ("storage", "数据目录", paths["data"]),
            ("tasks", "任务目录", paths["tasks"]),
            ("attempts", "尝试目录", paths["attempts"]),
            ("logs", "日志目录", paths["logs"]),
        ]
        for index, line in enumerate(self.store.recent_logs(limit=8) or ["暂无日志"]):
            rows.append((f"log_{index}", "日志", line))
        return rows

    @staticmethod
    def _two_line(title: str, subtitle: str) -> Text:
        prompt = Text()
        prompt.append(f"{title}\n", style="bold #f2f7fb")
        prompt.append(subtitle, style="#97afc2")
        return prompt

    def _problem_set_card(self, item: ProblemSetSummary) -> Text:
        meta_parts = [part for part in [item.course_name, item.teacher_name] if part]
        meta = "  |  ".join(meta_parts) if meta_parts else "未标注课程信息"
        progress = f"{item.problem_count} 题" if item.problem_count is not None else "题数未知"
        deadline = f"截止 {item.deadline}" if item.deadline else "无截止时间"
        detail = item.context or "Enter 打开题单，A 直接整套建队列。"
        return self._four_line(
            self._shorten(item.name, 52),
            self._shorten(meta, 52),
            self._shorten(f"{item.status or '未知'}  |  {progress}  |  {deadline}", 64),
            self._shorten(detail, 70),
        )

    def _problem_card(self, item: ProblemSummary) -> Text:
        mark = "[x]" if item.problem_id in self.problem_selection else "[ ]"
        status = "已通过" if item.accepted else (item.status_text or "状态未知")
        return self._three_line(
            self._shorten(f"{mark} {item.label}  {item.title}", 64),
            self._shorten(status, 64),
            "Enter 建单题队列，Space 勾选，A 用勾选结果或整套题建队列。",
        )

    def _task_item_card(self, item: TaskItem) -> Text:
        result = item.last_result.summary if item.last_result else "尚未提交"
        return self._three_line(
            self._shorten(f"{item.problem.label}  {item.problem.title}", 64),
            self._shorten(f"{STATUS_LABELS.get(item.status, item.status)}  |  尝试 {item.attempt_count}", 64),
            self._shorten(result, 74),
        )

    def _attempt_card(self, attempt: AttemptRecord) -> Text:
        result = STATUS_LABELS.get(
            attempt.submission_result.kind if attempt.submission_result else "pending",
            attempt.submission_result.kind if attempt.submission_result else "已生成",
        )
        return self._three_line(
            f"v{attempt.version}  {result}",
            attempt.created_at,
            self._shorten(attempt.edit_summary or "AI 自动生成版本", 74),
        )

    @staticmethod
    def _three_line(title: str, subtitle: str, detail: str) -> Text:
        prompt = Text()
        prompt.append(f"{title}\n", style="bold #f2f7fb")
        prompt.append(f"{subtitle}\n", style="#7cc3ff")
        prompt.append(detail, style="#97afc2")
        return prompt

    @staticmethod
    def _four_line(title: str, line2: str, line3: str, line4: str) -> Text:
        prompt = Text()
        prompt.append(f"{title}\n", style="bold #f2f7fb")
        prompt.append(f"{line2}\n", style="#97afc2")
        prompt.append(f"{line3}\n", style="#7cc3ff")
        prompt.append(line4, style="#97afc2")
        return prompt

    @staticmethod
    def _shorten(text: str, limit: int) -> str:
        clean = " ".join((text or "").split())
        if len(clean) <= limit:
            return clean
        return clean[: max(0, limit - 3)] + "..."

    def _attempt_renderable(self, attempt: AttemptRecord) -> Any:
        if self.detail_mode == "prompt":
            return Text(attempt.prompt, style="#dce7f0")
        if self.detail_mode == "result":
            text = attempt.submission_result.raw_text if attempt.submission_result else "暂无提交结果"
            return Text(text, style="#dce7f0")
        if self.detail_mode == "diff":
            diff = self._latest_attempt_diff()
            return Syntax(diff or "暂无可比较的版本差异。", "diff", theme="monokai", word_wrap=True)
        return Syntax(attempt.code, "c", theme="monokai", word_wrap=True)

    def _latest_attempt_diff(self) -> str:
        if len(self.current_attempts) < 2:
            return ""
        return self.engine.diff_attempt_versions(
            self.current_attempts,
            self.current_attempts[-2].version,
            self.current_attempts[-1].version,
        )

    @staticmethod
    def _setting_description(key: str | None) -> str:
        descriptions = {
            "policy": "提交策略决定生成答案后是立即提交、停下来确认，还是只生成不提交。",
            "auto_retry": "开启后，编译错误、答案错误、运行错误等结果会自动反馈给 AI 再修正。",
            "max_retries": "控制失败后的额外修正轮数，默认是 3 轮。",
            "solver_mode": "保守模式偏稳妥和可读性；激进模式偏快速通过与大幅重写。",
            "skip_accepted": "批量执行题集时自动跳过 PTA 已通过的题。",
            "stop_on_first_failure": "一旦有题彻底失败，就暂停整个队列，适合高风险作业。",
            "show_code": "在队列页默认预览最新代码，方便提交前复查。",
            "browser_visible": "控制完成登录后 PTA 浏览器是否继续保持可见。",
        }
        return descriptions.get(key or "", "选择左侧设置项后，这里会显示说明。")

    def _current_main_payload(self, expected_type):
        main_list = self.query_one("#main-list", KeyboardOptionList)
        index = main_list.highlighted if main_list.highlighted is not None else 0
        if index < 0 or index >= len(self._main_payloads):
            return None
        payload = self._main_payloads[index]
        if expected_type is str:
            return payload if isinstance(payload, str) else None
        return payload if isinstance(payload, expected_type) else None

    def _sync_queue_index(self) -> None:
        if not self.current_task or self.page != "queue":
            return
        item = self._current_main_payload(TaskItem)
        if item is None:
            return
        for index, candidate in enumerate(self.current_task.items):
            if candidate.item_id == item.item_id:
                self.current_task.current_index = index
                break

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "filter" or event.input.disabled:
            return
        self.problem_filter = event.value
        self._main_highlight = 0
        self._rebuild_main_list()
        self._update_detail()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "filter":
            self.query_one("#main-list", KeyboardOptionList).focus()

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if event.option_list.id == "nav-list":
            return
        self._main_highlight = event.option_index
        if self.page == "queue":
            self._sync_queue_index()
        self._update_detail()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "nav-list":
            if 0 <= event.option_index < len(self._nav_ids):
                self._switch_page(self._nav_ids[event.option_index])
            return
        self._main_highlight = event.option_index
        self._activate_main_selection()

    def _activate_main_selection(self) -> None:
        if self.page == "home":
            action = self._current_main_payload(str)
            if action == "refresh_sets":
                self.action_context_refresh()
            elif action == "resume_task":
                self.action_resume_last()
            elif action == "show_sets":
                self._switch_page("sets")
            elif action == "show_queue":
                self._switch_page("queue")
            return

        if self.page == "sets":
            item = self._current_main_payload(ProblemSetSummary)
            if item:
                self.load_problem_set_worker(item, False)
            return

        if self.page == "problems":
            item = self._current_main_payload(ProblemSummary)
            if item:
                self._create_single_problem_task(item)
            return

        if self.page == "queue":
            self._sync_queue_index()
            self._switch_page("attempts")
            return

        if self.page == "settings":
            self._apply_setting_action(self._current_main_payload(str))

    def action_focus_filter(self) -> None:
        widget = self.query_one("#filter", Input)
        if not widget.disabled:
            widget.focus()

    def action_leave_filter(self) -> None:
        widget = self.query_one("#filter", Input)
        if widget.has_focus:
            self.query_one("#main-list", KeyboardOptionList).focus()

    def action_context_refresh(self) -> None:
        if self.page in {"home", "sets"}:
            self.refresh_problem_sets_worker()
        elif self.page == "problems" and self.current_problem_set:
            self.load_problem_set_worker(self.current_problem_set, False)
        elif self.page == "queue":
            self.run_current_task_worker()
        elif self.page in {"attempts", "diagnostics"}:
            self._rebuild_main_list()
            self._update_detail()
            self._refresh_bars()

    def action_context_primary(self) -> None:
        if self.page == "sets":
            item = self._current_main_payload(ProblemSetSummary)
            if item:
                self.load_problem_set_worker(item, True)
        elif self.page == "problems":
            self._create_batch_or_full_task()
        elif self.page == "home":
            self._switch_page("sets")

    def action_toggle_mark(self) -> None:
        if self.page != "problems":
            return
        if self.query_one("#filter", Input).has_focus:
            return
        item = self._current_main_payload(ProblemSummary)
        if item is None:
            return
        if item.problem_id in self.problem_selection:
            self.problem_selection.remove(item.problem_id)
        else:
            self.problem_selection.add(item.problem_id)
        self._rebuild_main_list()
        self._update_detail()

    def action_submit_current(self) -> None:
        if self.page not in {"queue", "attempts"}:
            return
        if self.current_task is None:
            self._set_message("当前没有任务。")
            return
        self.submit_current_worker()

    def action_skip_current(self) -> None:
        if not self.current_task:
            self._set_message("当前没有任务。")
            return
        event = self.engine.skip_current(self.current_task)
        self.current_task = event.task
        self._switch_page("queue")
        self._set_message(event.message)

    def action_rerun_failed(self) -> None:
        if not self.current_task:
            self._set_message("当前没有任务。")
            return
        event = self.engine.rerun_failed(self.current_task)
        self.current_task = event.task
        self._switch_page("queue")
        self._set_message(event.message)

    def action_confirm_login(self) -> None:
        if not self.login_waiting:
            self._set_message("当前没有等待确认的登录流程。")
            return
        self.confirm_login_worker()

    def action_show_code(self) -> None:
        if not self.current_task:
            self._set_message("当前没有可查看的尝试记录。")
            return
        self.detail_mode = "code"
        self._switch_page("attempts")

    def action_show_prompt(self) -> None:
        if not self.current_task:
            self._set_message("当前没有可查看的尝试记录。")
            return
        self.detail_mode = "prompt"
        self._switch_page("attempts")

    def action_show_result(self) -> None:
        if not self.current_task:
            self._set_message("当前没有可查看的尝试记录。")
            return
        self.detail_mode = "result"
        self._switch_page("attempts")

    def action_show_diff(self) -> None:
        if not self.current_task:
            self._set_message("当前没有可查看的尝试记录。")
            return
        self.detail_mode = "diff"
        self._switch_page("attempts")

    def action_resume_last(self) -> None:
        task = self.store.latest_unfinished_task() or self.store.latest_task()
        if task is None:
            self._set_message("没有可恢复的任务。")
            return
        self.current_task = task
        self._switch_page("queue")
        self._set_message(f"已加载任务 {task.task_id}。")

    def _create_single_problem_task(self, item: ProblemSummary) -> None:
        if not self.current_problem_set:
            self._set_message("请先进入一个题集。")
            return
        task = self.engine.create_single_problem_task(item, self.preferences, self.current_problem_set)
        self.current_task = task
        self.problem_selection.clear()
        self._switch_page("queue")
        self._set_message(f"已为 {item.label} 创建单题任务。")

    def _create_batch_or_full_task(self) -> None:
        if not self.current_problem_set:
            self._set_message("请先进入一个题集。")
            return
        selected = [item for item in self.current_problems if item.problem_id in self.problem_selection]
        problems = selected or list(self.current_problems)
        if not problems:
            self._set_message("当前题集没有可用题目。")
            return
        task = self.engine.create_problem_set_task(self.current_problem_set, problems, self.preferences)
        self.current_task = task
        self.problem_selection.clear()
        self._switch_page("queue")
        scope = "勾选题目" if selected else "整套题"
        self._set_message(f"已根据{scope}创建队列，共 {len(problems)} 题。")

    def _apply_setting_action(self, key: str | None) -> None:
        if key == "policy":
            order = ["review_required", "auto_submit", "generate_only"]
            next_index = (order.index(self.preferences.submission_policy) + 1) % len(order)
            self.preferences = replace(self.preferences, submission_policy=order[next_index]).normalized()
        elif key == "auto_retry":
            self.preferences = replace(
                self.preferences,
                auto_retry_enabled=not self.preferences.auto_retry_enabled,
            ).normalized()
        elif key == "max_retries":
            next_retries = 0 if self.preferences.max_retries >= 5 else self.preferences.max_retries + 1
            self.preferences = replace(self.preferences, max_retries=next_retries).normalized()
        elif key == "solver_mode":
            mode = "aggressive" if self.preferences.solver_mode == "conservative" else "conservative"
            self.preferences = replace(self.preferences, solver_mode=mode).normalized()
        elif key == "skip_accepted":
            self.preferences = replace(self.preferences, skip_accepted=not self.preferences.skip_accepted).normalized()
        elif key == "stop_on_first_failure":
            self.preferences = replace(
                self.preferences,
                stop_on_first_failure=not self.preferences.stop_on_first_failure,
            ).normalized()
        elif key == "show_code":
            self.preferences = replace(
                self.preferences,
                show_full_code_before_submit=not self.preferences.show_full_code_before_submit,
            ).normalized()
        elif key == "browser_visible":
            visible = not self.preferences.browser_visible
            self.preferences = replace(self.preferences, browser_visible=visible).normalized()
            config.save_env("BROWSER_HEADLESS", False)
            config.save_env("BROWSER_HIDE_AFTER_LOGIN", not visible)
        else:
            return
        self._persist_preferences()
        self._switch_page("settings")
        self._set_message("设置已更新。")

    def _persist_preferences(self) -> None:
        self.preferences = self.store.save_preferences(self.preferences)
        if self.current_task and self.current_task.status in {"queued", "running", "paused"}:
            self.current_task.preferences = self.preferences
            self.store.save_task(self.current_task)

    @staticmethod
    def _quiet_call(callback, *args, **kwargs):
        with io.StringIO() as stdout_buffer, io.StringIO() as stderr_buffer:
            with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
                return callback(*args, **kwargs)

    def _ensure_client_worker(self, pending_action: str, payload: object | None) -> PTAClient | None:
        if self.client is None:
            self.client = PTAClient()
            self._quiet_call(self.client.start)

        if self.client.has_authenticated_session():
            return self.client

        if self._quiet_call(self.client.restore_saved_session):
            return self.client

        self._quiet_call(self.client.begin_manual_login)
        self.call_from_thread(self._set_pending_login, pending_action, payload)
        return None

    def _set_pending_login(self, pending_action: str, payload: object | None) -> None:
        self.login_waiting = True
        self.pending_action = (pending_action, payload)
        self._set_message("已打开 PTA 登录浏览器。完成登录后回到 TUI 按 L 继续。")

    @work(thread=True, exclusive=True, group="pta")
    def refresh_problem_sets_worker(self) -> None:
        client = self._ensure_client_worker("refresh_sets", None)
        if client is None:
            return
        try:
            problem_sets = self._quiet_call(client.list_problem_sets)
        except Exception as exc:
            self.call_from_thread(self._set_message, f"刷新题集失败：{exc}")
            return
        self.call_from_thread(self._apply_problem_sets, problem_sets)

    def _apply_problem_sets(self, problem_sets) -> None:
        self.problem_sets = [self.engine.problem_set_from_candidate(item) for item in problem_sets]
        self.store.save_problem_set_cache(self.problem_sets)
        self.problem_filter = ""
        self._switch_page("sets")
        self._set_message(f"已从 PTA 拉取 {len(self.problem_sets)} 个题集。")

    @work(thread=True, exclusive=True, group="pta")
    def load_problem_set_worker(self, problem_set: ProblemSetSummary, create_task: bool) -> None:
        client = self._ensure_client_worker("load_problem_set", (problem_set, create_task))
        if client is None:
            return
        try:
            rows = self._quiet_call(client.list_problems_for_set, problem_set.problem_set_id)
        except Exception as exc:
            self.call_from_thread(self._set_message, f"加载题集失败：{exc}")
            return
        problems = [self.engine.problem_from_row(row, problem_set_id=problem_set.problem_set_id) for row in rows]
        self.call_from_thread(self._apply_loaded_problem_set, problem_set, problems, create_task)

    def _apply_loaded_problem_set(
        self,
        problem_set: ProblemSetSummary,
        problems: list[ProblemSummary],
        create_task: bool,
    ) -> None:
        self.current_problem_set = problem_set
        self.current_problems = problems
        if problem_set.problem_count is None:
            problem_set.problem_count = len(problems)
            self.store.save_problem_set_cache(self.problem_sets)
        self.problem_filter = ""
        self.problem_selection.clear()
        if create_task:
            self._create_batch_or_full_task()
            return
        self._switch_page("problems")
        self._set_message(f"已加载题集《{problem_set.name}》，共 {len(problems)} 题。")

    @work(thread=True, exclusive=True, group="queue")
    def run_current_task_worker(self) -> None:
        task = self.current_task or self.store.latest_unfinished_task() or self.store.latest_task()
        if task is None:
            self.call_from_thread(self._set_message, "当前没有任务可继续。")
            return
        client = self._ensure_client_worker("run_task", task)
        if client is None:
            return
        task.preferences = self.preferences
        try:
            event = self.engine.continue_task(task, client)
        except Exception as exc:
            self.call_from_thread(self._set_message, f"运行队列失败：{exc}")
            return
        self.call_from_thread(self._apply_task_event, event)

    @work(thread=True, exclusive=True, group="queue")
    def submit_current_worker(self) -> None:
        if self.current_task is None:
            self.call_from_thread(self._set_message, "当前没有任务。")
            return
        client = self._ensure_client_worker("submit_current", self.current_task)
        if client is None:
            return
        try:
            event = self.engine.submit_current(self.current_task, client)
        except Exception as exc:
            self.call_from_thread(self._set_message, f"提交失败：{exc}")
            return
        self.call_from_thread(self._apply_task_event, event)

    def _apply_task_event(self, event) -> None:
        self.current_task = event.task
        if event.requires_review:
            self.detail_mode = "code"
        self._switch_page("queue")
        self._set_message(event.message)

    @work(thread=True, exclusive=True, group="login")
    def confirm_login_worker(self) -> None:
        if self.client is None:
            self.call_from_thread(self._set_message, "登录浏览器尚未启动。")
            return
        try:
            success = self._quiet_call(self.client.complete_manual_login)
        except Exception as exc:
            self.call_from_thread(self._set_message, f"登录校验失败：{exc}")
            return
        self.call_from_thread(self._finish_login, success)

    def _finish_login(self, success: bool) -> None:
        if not success:
            self._set_message("登录尚未完成。请在浏览器中完成 PTA 登录后再按 L。")
            return

        self.login_waiting = False
        pending = self.pending_action
        self.pending_action = None
        self._set_message("PTA 登录已确认，会话已保存。")

        if pending is None:
            return
        action, payload = pending
        if action == "refresh_sets":
            self.refresh_problem_sets_worker()
        elif action == "load_problem_set" and isinstance(payload, tuple):
            problem_set, create_task = payload
            self.load_problem_set_worker(problem_set, create_task)
        elif action == "run_task":
            self.run_current_task_worker()
        elif action == "submit_current":
            self.submit_current_worker()
