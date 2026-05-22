"""PTA 浏览器自动化客户端。"""

from __future__ import annotations

import json
import re
import time
from typing import Any, cast
from urllib.parse import urlparse

from playwright.sync_api import Browser, BrowserContext, ElementHandle, Page, Playwright, StorageState, sync_playwright

import config
from pta_diagnostics import DiagnosticRecorder
from pta_parsing import PTAPageParser
from pta_models import (
    AuthAttemptReport,
    BrowserLaunchPlan,
    PageLink,
    PageIdentity,
    ProblemContent,
    ProblemRow,
    ProblemSetPageSnapshot,
    ProblemSetCandidate,
    ProblemSetScanRecord,
    ProblemStatementSnapshot,
    ProblemTableSnapshot,
    ProblemTypePageSnapshot,
    ProblemTypeOption,
    ManualLoginOutcome,
    SubmissionResultSnapshot,
    dataclass_to_dict,
    now_iso,
)


class PTAClient:
    def __init__(self) -> None:
        self.playwright: Playwright | None = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.active_plan: BrowserLaunchPlan | None = None
        self.manual_login_plan: BrowserLaunchPlan | None = None
        self.last_auth_report: AuthAttemptReport | None = None
        self.diagnostics = DiagnosticRecorder(config.describe_storage())
        self.parser = PTAPageParser()

    def __enter__(self) -> "PTAClient":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()

    def start(self) -> None:
        if self.playwright is None:
            self.playwright = sync_playwright().start()
        if self.page is None:
            self._switch_browser(self._build_restore_plans()[0])

    def stop(self) -> None:
        try:
            if self.page:
                self.page.close()
            if self.context:
                self.context.close()
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
        except Exception:
            pass
        finally:
            self.playwright = None
            self.browser = None
            self.context = None
            self.page = None
            self.active_plan = None
            self.manual_login_plan = None

    def goto(self, url: str, wait: int = 1500) -> None:
        if not url.startswith("http"):
            url = config.PTA_BASE_URL + url
        page = self._require_page()
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(wait)

    def ensure_authenticated_session(self, force_manual_login: bool = False) -> bool:
        if not force_manual_login and self.restore_saved_session():
            return True
        return self.interactive_login_and_save_session()

    def restore_saved_session(self) -> bool:
        try:
            session_state = config.load_pta_session(None)
        except Exception:
            return False
        if not isinstance(session_state, dict) or not session_state:
            return False
        storage_state = cast(StorageState, cast(object, session_state))

        plans = self._build_restore_plans()
        for index, plan in enumerate(plans):
            self._switch_browser(plan, storage_state=storage_state)
            print(f"[*] 正在恢复本地 PTA 会话...（{plan.label}）")
            try:
                report = self._evaluate_session(plan, "")
            except Exception as exc:
                print(f"[!] 会话校验过程被中断：{exc}")
                report = AuthAttemptReport(
                    plan=plan,
                    login_page_url=self.page.url if self.page and not self.page.is_closed() else "",
                    failure_reason=f"会话校验异常：{exc}",
                )
            self.last_auth_report = report
            self.diagnostics.write_json("auth_debug.json", report)

            if report.session_ok:
                mode_hint = "浏览器界面已隐藏" if plan.headless else "浏览器保持可见"
                print(f"[*] 本地 PTA 会话可用。当前浏览器模式：{plan.label}，{mode_hint}。")
                return True

            reason = report.failure_reason or "会话不可用"
            print(f"[!] 当前会话恢复未通过校验：{reason}")
            if index + 1 < len(plans):
                print(f"[*] 正在切换浏览器兼容方案：{plans[index + 1].label}")

        config.clear_pta_session()
        return False

    def interactive_login_and_save_session(self) -> bool:
        outcome = self.begin_manual_login()
        if not outcome.success:
            print(f"[!] {outcome.message}")
            return False

        while True:
            confirm = input("继续校验登录态：").strip().lower()
            if confirm in {"q", "quit", "cancel"}:
                print("[*] 已取消手动登录。")
                return False

            outcome = self.complete_manual_login()
            if outcome.success:
                print("[*] 已确认当前 PTA 登录态。")
                return True

            print(f"[!] {outcome.message}")

    def begin_manual_login(self) -> ManualLoginOutcome:
        plan = BrowserLaunchPlan(
            name="manual-login",
            channel=(config.BROWSER_CHANNEL or "").strip(),
            headless=False,
            reason="manual login",
        )
        self.manual_login_plan = plan
        try:
            self._open_manual_login_browser(plan)
        except Exception as exc:
            browser_state, browser_label = self._browser_status()
            return ManualLoginOutcome(
                success=False,
                state="failed",
                message=f"打开登录浏览器失败：{exc}",
                error_kind="browser_launch_failed",
                browser_state=browser_state,
                browser_label=browser_label,
                next_action="open_login",
                interrupts_workflow=True,
                can_resume_client=False,
            )

        browser_state, browser_label = self._browser_status()
        return ManualLoginOutcome(
            success=True,
            state="logging_in",
            message="浏览器已打开，请在浏览器中完成登录后按 Enter 重新确认。",
            browser_state=browser_state,
            browser_label=browser_label,
            next_action="confirm_login",
            interrupts_workflow=True,
            can_resume_client=False,
        )

    def complete_manual_login(self) -> ManualLoginOutcome:
        plan = self.manual_login_plan
        if plan is None:
            outcome = self.begin_manual_login()
            if not outcome.success:
                return outcome
            plan = self.manual_login_plan
        if plan is None:
            raise RuntimeError("Manual login plan was not initialized.")

        if not self._has_live_page():
            try:
                self._open_manual_login_browser(plan)
            except Exception as exc:
                browser_state, browser_label = self._browser_status()
                return ManualLoginOutcome(
                    success=False,
                    state="failed",
                    message=f"登录浏览器已关闭，且重新打开失败：{exc}",
                    error_kind="browser_launch_failed",
                    browser_state=browser_state,
                    browser_label=browser_label,
                    next_action="confirm_login",
                    interrupts_workflow=True,
                    can_resume_client=False,
                )
            browser_state, browser_label = self._browser_status()
            return ManualLoginOutcome(
                success=False,
                state="logging_in",
                message="登录浏览器已关闭，已重新打开，请完成登录后再按 Enter 确认。",
                error_kind="browser_page_unavailable",
                browser_state=browser_state,
                browser_label=browser_label,
                next_action="confirm_login",
                interrupts_workflow=True,
                can_resume_client=False,
            )

        try:
            report = self._evaluate_session(plan, "")
        except Exception as exc:
            browser_state, browser_label = self._browser_status()
            return ManualLoginOutcome(
                success=False,
                state="failed",
                message=f"登录确认失败：{exc}",
                error_kind="session_confirm_failed",
                browser_state=browser_state,
                browser_label=browser_label,
                next_action="confirm_login",
                interrupts_workflow=True,
                can_resume_client=False,
            )

        self.last_auth_report = report
        self.diagnostics.write_json("auth_debug.json", report)

        if report.session_ok:
            session_state = self._require_context().storage_state()
            config.save_pta_session(session_state)
            self._attempt_background_handoff(session_state, plan)
            self.manual_login_plan = None
            browser_state, browser_label = self._browser_status()
            return ManualLoginOutcome(
                success=True,
                state="ready",
                message="PTA 登录已确认。",
                browser_state=browser_state,
                browser_label=browser_label,
                next_action="none",
                interrupts_workflow=False,
                can_resume_client=True,
            )

        print(f"[!] 当前仍未获得有效登录态：{report.failure_reason or '未知原因'}")
        print("[*] 请在浏览器中继续完成登录后，再回到终端按回车重试。")
        browser_state, browser_label = self._browser_status()
        return ManualLoginOutcome(
            success=False,
            state="logging_in" if report.failure_kind == "login_incomplete" else "failed",
            message=report.failure_reason or "当前仍未获得有效登录态。",
            error_kind=report.failure_kind or "login_incomplete",
            browser_state=browser_state,
            browser_label=browser_label,
            next_action="confirm_login",
            interrupts_workflow=True,
            can_resume_client=False,
        )

    def list_problem_sets(self) -> list[ProblemSetCandidate]:
        source_urls = [
            f"{config.PTA_BASE_URL}/problem-sets/active",
            f"{config.PTA_BASE_URL}/problem-sets/dashboard",
            f"{config.PTA_BASE_URL}/course-class",
        ]
        problem_sets: list[ProblemSetCandidate] = []
        seen_problem_sets: set[str] = set()
        scan_records: list[ProblemSetScanRecord] = []
        active_page_candidates: list[ProblemSetCandidate] = []

        for source_url in source_urls:
            if source_url.endswith("/problem-sets/dashboard") and active_page_candidates:
                break

            snapshot = self.capture_problem_set_page(source_url, wait=2000)
            identity = self._capture_identity(source_url)
            notes: list[str] = []
            current_page_sets = self.parser.parse_problem_set_candidates(snapshot)
            if not identity.looks_authenticated():
                notes.append("page does not look authenticated")
                scan_records.append(
                    ProblemSetScanRecord(
                        page=source_url,
                        final_url=identity.final_url,
                        title=identity.title,
                        identity=identity,
                        problem_sets=current_page_sets,
                        intermediate_links=[link.href for link in snapshot.links],
                        notes=notes,
                    )
                )
                continue

            if source_url.endswith("/problem-sets/active"):
                active_page_candidates = list(current_page_sets)
                if current_page_sets:
                    notes.append("active page already yielded problem-set candidates")

            scan_records.append(
                ProblemSetScanRecord(
                    page=source_url,
                    final_url=identity.final_url,
                    title=identity.title,
                    identity=identity,
                    problem_sets=current_page_sets,
                    intermediate_links=[link.href for link in snapshot.links],
                    notes=notes,
                )
            )
            print(f"[*] problem set scan: {source_url} -> {len(current_page_sets)} candidate(s)")

            for item in current_page_sets:
                if item.id in seen_problem_sets:
                    continue
                seen_problem_sets.add(item.id)
                problem_sets.append(item)

            if source_url.endswith("/problem-sets/active") and current_page_sets:
                break

        self.diagnostics.write_json(
            "problem_set_scan.json",
            {
                "records": scan_records,
                "unique_problem_set_count": len(problem_sets),
                "unique_problem_sets": problem_sets,
            },
        )
        return sorted(problem_sets, key=lambda item: (-item.score, item.order, item.name))

    def capture_problem_set_page(self, path: str = "/problem-sets/active", wait: int = 2500) -> ProblemSetPageSnapshot:
        target_url = path if path.startswith("http") else f"{config.PTA_BASE_URL}{path}"
        self.goto(target_url, wait=wait)
        slug = self._slugify_path(urlparse(target_url).path or "problem_set")
        return self._capture_current_snapshot(
            ProblemSetPageSnapshot,
            target_url=target_url,
            slug=slug,
        )

    def capture_problem_type_page(self) -> ProblemTypePageSnapshot:
        page = self._require_page()
        slug = self._slugify_path(urlparse(page.url).path or "problem_type")
        return self._capture_current_snapshot(
            ProblemTypePageSnapshot,
            target_url=page.url,
            slug=f"{slug}_types",
        )

    def capture_problem_table_page(self, set_id: str = "") -> ProblemTableSnapshot:
        page = self._require_page()
        slug_source = set_id or urlparse(page.url).path or "problem_table"
        slug = self._slugify_path(slug_source)
        return self._capture_current_snapshot(
            ProblemTableSnapshot,
            target_url=page.url,
            slug=f"{slug}_table",
        )

    def capture_problem_statement_page(self, url: str = "") -> ProblemStatementSnapshot:
        page = self._require_page()
        target_url = url or page.url
        slug_source = urlparse(target_url).path or "problem"
        slug = self._slugify_path(slug_source)
        return self._capture_current_snapshot(
            ProblemStatementSnapshot,
            target_url=target_url,
            slug=f"{slug}_statement",
        )

    def capture_submission_result_snapshot(self) -> SubmissionResultSnapshot:
        page = self._require_page()
        slug = self._slugify_path(urlparse(page.url).path or "submission_result")
        snapshot = self._capture_current_snapshot(
            SubmissionResultSnapshot,
            target_url=page.url,
            slug=f"{slug}_result",
        )
        snapshot.result_regions = self.parser.extract_submission_result_regions(snapshot)
        self.diagnostics.write_json_path(snapshot.json_path, self._snapshot_summary(snapshot))
        return snapshot

    def enter_problem_set(self, set_id: str) -> None:
        self.goto(f"{config.PTA_BASE_URL}/problem-sets/{set_id}", wait=1500)
        print(f"[*] 已进入题集：{set_id}")

    def enter_problem_set_answering(self, set_id: str) -> None:
        self.enter_problem_set(set_id)
        page = self.page
        if page is None:
            return
        start_button = self._find_answer_entry_control()
        if not start_button:
            return
        try:
            start_button.click()
        except Exception:
            page.evaluate("(button) => button.click()", start_button)
        page.wait_for_timeout(2000)

    def current_browser_mode(self) -> str:
        return self.active_plan.label if self.active_plan else "disconnected"

    def has_authenticated_session(self) -> bool:
        return bool(self.last_auth_report and self.last_auth_report.session_ok)

    def _require_page(self) -> Page:
        if self.page is None:
            raise RuntimeError("PTA browser page is not available.")
        return self.page

    def _require_context(self) -> BrowserContext:
        if self.context is None:
            raise RuntimeError("PTA browser context is not available.")
        return self.context

    def _require_playwright(self) -> Playwright:
        if self.playwright is None:
            self.playwright = sync_playwright().start()
        return self.playwright

    def open_problem_url(self, url: str) -> None:
        self.goto(url, wait=1200)
        page = self._require_page()
        try:
            page.wait_for_selector(".render-markdown, .markdown-body, article, .problem-desc", timeout=5000)
        except Exception:
            page.wait_for_timeout(1200)

    def list_problems_for_set(self, set_id: str) -> list[ProblemRow]:
        self.enter_problem_set_answering(set_id)
        self.goto_preferred_problem_type()
        return self.list_problems_in_table(set_id)

    def _find_answer_entry_control(self) -> ElementHandle | None:
        page = self.page
        if page is None:
            return None
        for control in page.query_selector_all("button, a[role='button'], [role='button']"):
            if self._is_visible_answer_entry_control(control):
                return control
        return None

    @staticmethod
    def _is_visible_answer_entry_control(control: ElementHandle) -> bool:
        try:
            if not control.is_visible():
                return False
        except Exception:
            return False
        try:
            if hasattr(control, "is_enabled") and not control.is_enabled():
                return False
        except Exception:
            return False
        texts: list[str] = []
        for getter_name in ("inner_text", "text_content"):
            getter = getattr(control, getter_name, None)
            if callable(getter):
                try:
                    texts.append(str(getter() or ""))
                except Exception:
                    pass
        for attr_name in ("aria-label", "title"):
            try:
                texts.append(str(control.get_attribute(attr_name) or ""))
            except Exception:
                pass
        label = " ".join(" ".join(text.split()) for text in texts).strip()
        return PTAClient._looks_like_answer_entry_label(label)

    @staticmethod
    def _looks_like_answer_entry_label(label: str) -> bool:
        normalized = " ".join(str(label or "").split()).casefold()
        if not normalized:
            return False
        allowed_labels = {
            "开始答题",
            "开始作答",
            "继续答题",
            "继续作答",
            "进入答题",
            "start",
            "start answering",
            "continue",
            "continue answering",
            "resume",
            "resume answering",
        }
        return normalized in allowed_labels or any(text in normalized for text in ("开始答题", "开始作答", "继续答题", "继续作答"))

    def list_problem_types(self) -> list[ProblemTypeOption]:
        snapshot = self.capture_problem_type_page()
        return self.parser.parse_problem_type_options(snapshot)

    def goto_problem_type(self, type_url: str) -> None:
        if not type_url.startswith("http"):
            type_url = config.PTA_BASE_URL + type_url
        self.goto(type_url, wait=1000)

    def goto_preferred_problem_type(self) -> None:
        problem_types = self.list_problem_types()
        valid_types = [
            item
            for item in problem_types
            if any(keyword in item.name for keyword in ["函数", "编程", "Programming", "Function"])
        ]
        target = valid_types[0] if valid_types else (problem_types[0] if problem_types else None)
        if target:
            self.goto_problem_type(target.url)

    def list_problems_in_table(self, set_id: str = "") -> list[ProblemRow]:
        page = self._require_page()
        try:
            page.wait_for_selector("table.DataTable_PaQds", timeout=5000)
        except Exception:
            pass
        snapshot = self.capture_problem_table_page(set_id)
        return self.parser.parse_problem_rows(snapshot)

    def click_problem_row(self, row_index: int) -> None:
        page = self._require_page()
        rows = page.query_selector_all("table.DataTable_PaQds tbody tr")
        if not rows:
            rows = page.query_selector_all("table tbody tr")

        if row_index >= len(rows):
            raise IndexError(f"行索引 {row_index} 超出范围（共 {len(rows)} 行）。")

        row = rows[row_index]
        link = row.query_selector("a[data-e2e='problem-set-problem-list-link']") or row.query_selector("td a")
        if link:
            link.click()
        else:
            row.click()

        try:
            page.wait_for_selector(".render-markdown, .markdown-body, article, .problem-desc", timeout=5000)
        except Exception:
            page.wait_for_timeout(1500)

        print("[*] 题目已打开。")

    def get_problem_content(self) -> ProblemContent:
        snapshot = self.capture_problem_statement_page(self._require_page().url)
        return self.parser.parse_problem_content(snapshot)

    def find_code_editor_and_fill(self, code: str) -> bool:
        page = self._require_page()
        for editor in page.query_selector_all(".cm-editor"):
            if editor.query_selector(".cm-content[contenteditable='false']"):
                continue
            content = editor.query_selector(".cm-content")
            if not content:
                continue
            content.click()
            time.sleep(0.2)
            page.keyboard.press("Control+a")
            time.sleep(0.1)
            try:
                page.evaluate("text => navigator.clipboard.writeText(text)", code)
                page.keyboard.press("Control+v")
            except Exception:
                page.keyboard.insert_text(code)
            time.sleep(0.3)
            print("[*] 已将代码填入 CodeMirror 编辑器。")
            return True

        textarea = page.query_selector("textarea.inputarea")
        if textarea:
            textarea.click()
            textarea.fill(code)
            print("[*] 已将代码填入 Monaco 文本框。")
            return True

        for textarea in page.query_selector_all("textarea"):
            if textarea.is_visible():
                textarea.click()
                textarea.fill(code)
                print("[*] 已将代码填入文本框。")
                return True

        return False

    def find_and_click_submit(self) -> bool:
        page = self._require_page()
        for selector in self._submit_button_selectors():
            button = page.query_selector(selector)
            if button and button.is_enabled():
                button.click()
                print("[*] 已点击提交。")
                time.sleep(2)
                return True
        return False

    def get_submit_result(self) -> str:
        time.sleep(1)
        for _ in range(5):
            snapshot = self.capture_submission_result_snapshot()
            if snapshot.result_regions:
                return "\n".join(snapshot.result_regions)
            if snapshot.body_text.strip():
                return snapshot.body_text.strip()
            time.sleep(1)
        return ""

    def inspect_identity(self, url: str, wait: int = 1500) -> PageIdentity:
        self.goto(url, wait=wait)
        return self._capture_identity(target_url=url)

    def _build_restore_plans(self) -> list[BrowserLaunchPlan]:
        configured_channel = (config.BROWSER_CHANNEL or "").strip()
        prefer_hidden_runtime = self._prefer_hidden_runtime()
        candidates = [
            BrowserLaunchPlan("preferred-hidden", configured_channel, prefer_hidden_runtime, "登录后隐藏浏览器"),
            BrowserLaunchPlan("chromium-hidden", "", prefer_hidden_runtime, "隐藏浏览器兼容回退"),
            BrowserLaunchPlan("preferred-headed", configured_channel, False, "界面兼容回退"),
            BrowserLaunchPlan("chromium-headed", "", False, "Chromium 兼容回退"),
            BrowserLaunchPlan("msedge-headed", "msedge", False, "Edge 兼容回退"),
        ]
        plans: list[BrowserLaunchPlan] = []
        seen: set[tuple[str, bool]] = set()
        for candidate in candidates:
            if candidate.headless and not prefer_hidden_runtime:
                continue
            key = (candidate.channel or "chromium", candidate.headless)
            if key in seen:
                continue
            seen.add(key)
            plans.append(candidate)
        return plans

    def _build_hidden_handoff_plans(self, current_channel: str) -> list[BrowserLaunchPlan]:
        if not self._prefer_hidden_runtime():
            return []

        candidates = [
            BrowserLaunchPlan("post-login-hidden", current_channel, True, "登录后隐藏浏览器"),
            BrowserLaunchPlan("post-login-chromium-hidden", "", True, "Chromium 隐藏兼容回退"),
            BrowserLaunchPlan("post-login-msedge-hidden", "msedge", True, "Edge 隐藏兼容回退"),
        ]
        plans: list[BrowserLaunchPlan] = []
        seen: set[str] = set()
        for candidate in candidates:
            key = candidate.channel or "chromium"
            if key in seen:
                continue
            seen.add(key)
            plans.append(candidate)
        return plans

    @staticmethod
    def _prefer_hidden_runtime() -> bool:
        return bool(config.BROWSER_HEADLESS or config.BROWSER_HIDE_AFTER_LOGIN)

    def _switch_browser(self, plan: BrowserLaunchPlan, storage_state: StorageState | None = None) -> None:
        playwright = self._require_playwright()

        if self.page:
            try:
                self.page.close()
            except Exception:
                pass
        if self.context:
            try:
                self.context.close()
            except Exception:
                pass
        if self.browser:
            try:
                self.browser.close()
            except Exception:
                pass

        if plan.channel:
            self.browser = playwright.chromium.launch(headless=plan.headless, channel=plan.channel)
        else:
            self.browser = playwright.chromium.launch(headless=plan.headless)
        if storage_state:
            self.context = self.browser.new_context(
                permissions=["clipboard-read", "clipboard-write"],
                storage_state=storage_state,
            )
        else:
            self.context = self.browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        self.page = self.context.new_page()
        self.active_plan = plan

    def _open_manual_login_browser(self, plan: BrowserLaunchPlan) -> None:
        self._switch_browser(plan)
        self.goto("https://pintia.cn/auth/login", wait=1200)
        print("[*] 已打开隔离浏览器，请手动完成 PTA 登录和验证码。")
        print("[*] 登录成功并进入 PTA 后，回到终端按回车继续。输入 q 取消。")

    def _browser_status(self) -> tuple[str, str]:
        try:
            mode = self.current_browser_mode()
        except Exception as exc:
            return ("unavailable", f"PTA 浏览器状态不可读：{exc}")
        if mode == "disconnected":
            return ("detached", "PTA 浏览器已断开。")
        normalized_mode = mode.lower()
        if "headless" in normalized_mode or "hidden" in normalized_mode or "无头" in mode:
            return ("hidden", mode)
        return ("visible_login", mode)

    def _has_live_page(self) -> bool:
        if not self.page or not self.browser or not self.context:
            return False
        try:
            return not self.page.is_closed()
        except Exception:
            return False

    def _attempt_background_handoff(self, session_state: StorageState, visible_plan: BrowserLaunchPlan) -> bool:
        hidden_plans = self._build_hidden_handoff_plans(visible_plan.channel)
        if not hidden_plans:
            return False

        for plan in hidden_plans:
            try:
                self._switch_browser(plan, storage_state=session_state)
                report = self._evaluate_session(plan, "")
            except Exception as exc:
                print(f"[!] 隐藏浏览器接管失败：{exc}")
                continue

            self.last_auth_report = report
            self.diagnostics.write_json("auth_debug.json", report)
            if report.session_ok:
                print(f"[*] 登录后已切换到隐藏浏览器继续执行：{plan.label}")
                return True

        print("[*] 隐藏浏览器尝试未通过校验，已回退到有界面模式继续执行。")
        self._switch_browser(visible_plan, storage_state=session_state)
        return False

    def _evaluate_session(self, plan: BrowserLaunchPlan, login_error: str) -> AuthAttemptReport:
        page = self._require_page()
        report = AuthAttemptReport(
            plan=plan,
            login_error_message=login_error,
            login_page_url=page.url,
        )
        report.dashboard_identity = self.inspect_identity(f"{config.PTA_BASE_URL}/problem-sets/dashboard", wait=1200)
        report.active_identity = self.inspect_identity(f"{config.PTA_BASE_URL}/problem-sets/active", wait=1800)
        report.profile_identity = self.inspect_identity(f"{config.PTA_BASE_URL}/settings/profile", wait=1200)

        if login_error:
            report.failure_kind = "session_confirm_failed"
            report.failure_reason = login_error
            return report

        if not report.dashboard_identity.looks_authenticated():
            report.failure_kind = "page_unavailable"
            report.failure_reason = "dashboard 页面未识别到有效登录态"
            return report

        if report.active_identity.has_route_level_issue():
            report.failure_kind = "page_unavailable"
            report.failure_reason = "active 页面将当前会话识别为 Guest 或返回“用户不存在”"
            return report

        if report.active_identity.login_button_present:
            report.failure_kind = "login_incomplete"
            report.failure_reason = "active 页面仍显示登录按钮"
            return report

        report.session_ok = True
        return report

    def _capture_identity(self, target_url: str) -> PageIdentity:
        page = self._require_page()
        markers = page.evaluate(
            """
            () => {
              const bodyText = document.body ? document.body.innerText || "" : "";
              const normalize = (text) => (text || "").replace(/\\s+/g, " ").trim();
              const visibleTexts = Array.from(document.querySelectorAll("button, a")).map((node) => {
                const style = window.getComputedStyle(node);
                if (style.display === "none" || style.visibility === "hidden") {
                  return "";
                }
                return normalize(node.innerText || node.textContent || "");
              }).filter(Boolean);
              const loginFormPresent = Boolean(
                document.querySelector('input[type="password"]') &&
                document.querySelector('button[type="submit"]')
              );
              return {
                loginFormPresent,
                loginButtonPresent: visibleTexts.includes("登录"),
                logoutEntryPresent: visibleTexts.some((text) => ["退出", "登出", "注销", "Logout"].includes(text)),
                guestMarkerPresent: bodyText.includes("Guest"),
                userMissingErrorPresent: bodyText.includes("用户不存在"),
                errorMessages: Array.from(document.querySelectorAll(".notification-message, .ant-message, [class*=error]"))
                  .map((node) => normalize(node.innerText || node.textContent || ""))
                  .filter(Boolean)
                  .slice(0, 8),
                storageKeys: Object.keys(window.localStorage || {}),
              };
            }
            """
        )
        if not isinstance(markers, dict):
            markers = {}
        cookies = self.context.cookies([config.PTA_BASE_URL]) if self.context else []
        auth_cookie_names = sorted(
            {
                str(cookie.get("name") or "")
                for cookie in cookies
                if "pintia.cn" in (cookie.get("domain") or "")
            }
        )
        auth_cookie_names = [name for name in auth_cookie_names if name]
        storage_keys = markers.get("storageKeys")
        error_messages = markers.get("errorMessages")
        return PageIdentity(
            target_url=target_url,
            final_url=page.url,
            title=self._safe_page_title(),
            login_form_present=bool(markers.get("loginFormPresent")),
            login_button_present=bool(markers.get("loginButtonPresent")),
            logout_entry_present=bool(markers.get("logoutEntryPresent")),
            guest_marker_present=bool(markers.get("guestMarkerPresent")),
            user_missing_error_present=bool(markers.get("userMissingErrorPresent")),
            auth_cookie_names=auth_cookie_names,
            storage_keys=[str(item) for item in storage_keys] if isinstance(storage_keys, list) else [],
            error_messages=[str(item) for item in error_messages] if isinstance(error_messages, list) else [],
        )

    def _collect_problem_sets_from_current_page(self, source_url: str) -> list[ProblemSetCandidate]:
        snapshot = self._capture_current_snapshot(
            ProblemSetPageSnapshot,
            target_url=source_url,
            slug=self._slugify_path(urlparse(source_url).path or "problem_set"),
            persist=False,
        )
        return self.parser.parse_problem_set_candidates(snapshot)

    def _collect_all_links(self) -> list[dict[str, str]]:
        return [{"text": link.text, "href": link.href} for link in self._collect_page_links()]

    def _safe_page_title(self) -> str:
        try:
            return self._require_page().title()
        except Exception:
            return ""

    def _collect_page_links(self) -> list[PageLink]:
        page = self._require_page()
        links: list[PageLink] = []
        for item in page.query_selector_all("a[href], [data-href]"):
            href = self._normalize_site_url(
                (item.get_attribute("href") or item.get_attribute("data-href") or "").strip()
            )
            text = item.inner_text().strip() or (item.get_attribute("title") or item.get_attribute("aria-label") or "").strip()
            if not href and not text:
                continue
            links.append(PageLink(text=text.replace("\n", " ").strip()[:200], href=href))
        return links

    def _capture_current_snapshot(
        self,
        snapshot_type,
        *,
        target_url: str,
        slug: str,
        persist: bool = True,
    ):
        page = self._require_page()
        captured_at = now_iso()
        html = page.content()
        body_text = page.inner_text("body")
        links = self._collect_page_links()
        paths: dict[str, str] = {"html": "", "text": "", "json": "", "screenshot": ""}
        if persist:
            page_kind = getattr(snapshot_type, "page_kind", snapshot_type.__name__)
            sample_paths = self.diagnostics.build_sample_paths(page_kind, slug, captured_at)
            self.diagnostics.write_text(sample_paths["html"], html)
            self.diagnostics.write_text(sample_paths["text"], body_text)
            page.screenshot(path=str(sample_paths["screenshot"]), full_page=True)
            paths = {
                "html": str(sample_paths["html"]),
                "text": str(sample_paths["text"]),
                "json": str(sample_paths["json"]),
                "screenshot": str(sample_paths["screenshot"]),
            }

        snapshot = snapshot_type(
            target_url=target_url,
            final_url=page.url,
            title=self._safe_page_title(),
            captured_at=captured_at,
            html=html,
            body_text=body_text,
            links=links,
            html_path=paths["html"],
            text_path=paths["text"],
            screenshot_path=paths["screenshot"],
            json_path=paths["json"],
        )
        if persist and snapshot.json_path:
            self.diagnostics.write_json_path(snapshot.json_path, self._snapshot_summary(snapshot))
        return snapshot

    def _snapshot_summary(self, snapshot) -> dict[str, Any]:
        payload = dataclass_to_dict(snapshot)
        payload.pop("html", None)
        payload["body_preview"] = snapshot.body_text[:500]
        payload["link_count"] = len(snapshot.links)
        return payload

    @staticmethod
    def _normalize_site_url(href: str) -> str:
        if not href:
            return ""
        if href.startswith("/"):
            return config.PTA_BASE_URL + href
        return href

    @staticmethod
    def _slugify_path(path: str) -> str:
        cleaned = path.strip("/").replace("/", "_").replace("-", "_")
        return cleaned or "page"

    @staticmethod
    def _submit_button_selectors() -> list[str]:
        submit_texts = ["提交本题作答", "提交", "提交答案", "Submit"]
        selectors = [f'button:has-text("{text}")' for text in submit_texts]
        selectors.extend(['button[type="submit"]', ".ant-btn-primary"])
        return selectors
