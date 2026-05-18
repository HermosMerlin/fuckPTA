"""PTA 浏览器自动化客户端。"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import urlparse

from playwright.sync_api import BrowserContext, ElementHandle, Page, sync_playwright

import config
from pta_diagnostics import DiagnosticRecorder
from pta_models import (
    AuthAttemptReport,
    BrowserLaunchPlan,
    PageIdentity,
    PageInspectionResult,
    ProblemContent,
    ProblemRow,
    ProblemSetCandidate,
    ProblemSetScanRecord,
    ProblemTypeOption,
    dataclass_to_dict,
)


class PTAClient:
    def __init__(self) -> None:
        self.playwright = None
        self.browser = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.active_plan: BrowserLaunchPlan | None = None
        self.manual_login_plan: BrowserLaunchPlan | None = None
        self.last_auth_report: AuthAttemptReport | None = None
        self.diagnostics = DiagnosticRecorder(config.describe_storage())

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
        self.page.goto(url, wait_until="domcontentloaded", timeout=20000)
        self.page.wait_for_timeout(wait)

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

        plans = self._build_restore_plans()
        for index, plan in enumerate(plans):
            self._switch_browser(plan, storage_state=session_state)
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
        plan = BrowserLaunchPlan(
            name="manual-login",
            channel=(config.BROWSER_CHANNEL or "").strip(),
            headless=False,
            reason="手动登录",
        )
        self._open_manual_login_browser(plan)

        while True:
            confirm = input("继续校验登录态：").strip().lower()
            if confirm in {"q", "quit", "cancel"}:
                print("[*] 已取消手动登录。")
                return False

            if not self._has_live_page():
                print("[!] 登录浏览器窗口已关闭，正在重新打开。")
                self._open_manual_login_browser(plan)
                continue

            try:
                report = self._evaluate_session(plan, "")
            except Exception as exc:
                print(f"[!] 登录校验过程异常：{exc}")
                print("[*] 将重新打开手动登录窗口，请重新完成登录后再继续。")
                self._open_manual_login_browser(plan)
                continue

            self.last_auth_report = report
            self.diagnostics.write_json("auth_debug.json", report)

            if report.session_ok:
                session_state = self.context.storage_state()
                config.save_pta_session(session_state)
                print("[*] 已保存加密 PTA 会话，后续运行会优先复用。")
                self._attempt_background_handoff(session_state, plan)
                return True

            print(f"[!] 当前仍未获得有效登录态：{report.failure_reason or '未知原因'}")
            print("[*] 请在浏览器中继续完成登录后，再回到终端按回车重试。")

    def begin_manual_login(self) -> None:
        plan = BrowserLaunchPlan(
            name="manual-login",
            channel=(config.BROWSER_CHANNEL or "").strip(),
            headless=False,
            reason="manual login",
        )
        self.manual_login_plan = plan
        self._open_manual_login_browser(plan)

    def complete_manual_login(self) -> bool:
        plan = self.manual_login_plan
        if plan is None:
            self.begin_manual_login()
            plan = self.manual_login_plan

        if not self._has_live_page():
            self._open_manual_login_browser(plan)
            return False

        try:
            report = self._evaluate_session(plan, "")
        except Exception:
            self._open_manual_login_browser(plan)
            return False

        self.last_auth_report = report
        self.diagnostics.write_json("auth_debug.json", report)

        if not report.session_ok:
            return False

        session_state = self.context.storage_state()
        config.save_pta_session(session_state)
        self._attempt_background_handoff(session_state, plan)
        self.manual_login_plan = None
        return True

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

            identity = self.inspect_identity(source_url, wait=2000)
            notes: list[str] = []
            if not identity.looks_authenticated():
                notes.append("页面未呈现可用登录态")
                scan_records.append(
                    ProblemSetScanRecord(
                        page=source_url,
                        final_url=identity.final_url,
                        title=identity.title,
                        identity=identity,
                        notes=notes,
                    )
                )
                continue

            current_page_sets = self._collect_problem_sets_from_current_page(source_url)
            if source_url.endswith("/problem-sets/active"):
                active_page_candidates = list(current_page_sets)
                if current_page_sets:
                    notes.append("已在进行中题集页找到结果，停止继续扩大搜索范围")

            scan_records.append(
                ProblemSetScanRecord(
                    page=source_url,
                    final_url=identity.final_url,
                    title=identity.title,
                    identity=identity,
                    problem_sets=current_page_sets,
                    intermediate_links=[],
                    notes=notes,
                )
            )
            print(f"[*] 题集扫描：{source_url} -> 发现 {len(current_page_sets)} 个候选题集")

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

    def inspect_problem_set_page(self, path: str = "/problem-sets/active") -> PageInspectionResult:
        target_url = path if path.startswith("http") else f"{config.PTA_BASE_URL}{path}"
        identity = self.inspect_identity(target_url, wait=2500)

        slug = self._slugify_path(urlparse(target_url).path or "page")
        paths = self.diagnostics.build_inspection_paths(slug)
        html = self.page.content()
        body_text = self.page.inner_text("body")
        self.diagnostics.write_text(paths["html"], html)
        self.diagnostics.write_text(paths["text"], body_text)
        self.page.screenshot(path=str(paths["screenshot"]), full_page=True)

        links = self._collect_all_links()
        result = PageInspectionResult(
            target_url=target_url,
            final_url=identity.final_url,
            title=identity.title,
            identity=identity,
            problem_set_candidates=self._collect_problem_sets_from_current_page(target_url),
            all_links=links,
            html_path=str(paths["html"]),
            text_path=str(paths["text"]),
            screenshot_path=str(paths["screenshot"]),
            json_path=str(paths["json"]),
        )
        self.diagnostics.write_text(
            paths["json"],
            json.dumps(dataclass_to_dict(result), ensure_ascii=False, indent=2),
        )
        return result

    def enter_problem_set(self, set_id: str) -> None:
        self.goto(f"{config.PTA_BASE_URL}/problem-sets/{set_id}", wait=1500)
        print(f"[*] 已进入题集：{set_id}")

    def current_browser_mode(self) -> str:
        return self.active_plan.label if self.active_plan else "disconnected"

    def has_authenticated_session(self) -> bool:
        return bool(self.last_auth_report and self.last_auth_report.session_ok)

    def open_problem_url(self, url: str) -> None:
        self.goto(url, wait=1200)
        try:
            self.page.wait_for_selector(".render-markdown, .markdown-body, article, .problem-desc", timeout=5000)
        except Exception:
            self.page.wait_for_timeout(1200)

    def list_problems_for_set(self, set_id: str) -> list[ProblemRow]:
        self.enter_problem_set(set_id)
        self.goto_preferred_problem_type()
        return self.list_problems_in_table()

    def list_problem_types(self) -> list[ProblemTypeOption]:
        problem_types: list[ProblemTypeOption] = []
        for tab in self.page.query_selector_all('a[href*="/exam/problems/type/"]'):
            href = tab.get_attribute("href") or ""
            text_node = tab.query_selector('[class*="text-raw"]')
            text = text_node.inner_text().strip() if text_node else tab.inner_text().strip()
            clean_name = text.split("\n")[0].strip() if text else ""
            if clean_name and "/type/" in href:
                problem_types.append(ProblemTypeOption(name=clean_name, url=href))
        return problem_types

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

    def list_problems_in_table(self) -> list[ProblemRow]:
        try:
            self.page.wait_for_selector("table.DataTable_PaQds", timeout=5000)
        except Exception:
            pass

        rows = self.page.query_selector_all("table.DataTable_PaQds tbody tr")
        if not rows:
            rows = self.page.query_selector_all("table tbody tr")

        problems: list[ProblemRow] = []
        for row_index, row in enumerate(rows):
            cells = row.query_selector_all("td")
            if len(cells) < 4:
                continue

            row_text = row.inner_text().strip()
            label = cells[1].inner_text().strip()
            title_link = cells[2].query_selector("a")
            title = title_link.inner_text().strip() if title_link else cells[2].inner_text().strip()
            problem_url = self._normalize_site_url((title_link.get_attribute("href") or "").strip()) if title_link else ""
            status_text = " | ".join(
                cell.inner_text().strip().replace("\n", " ")
                for cell in cells
                if cell.inner_text().strip()
            )
            if label and title and ("-" in label or len(title) > 1):
                problems.append(
                    ProblemRow(
                        label=label,
                        title=title,
                        row_index=row_index,
                        url=problem_url,
                        status_text=status_text[:240] or row_text[:240],
                        accepted=self._text_looks_accepted(row_text),
                    )
                )

        return problems

    def click_problem_row(self, row_index: int) -> None:
        rows = self.page.query_selector_all("table.DataTable_PaQds tbody tr")
        if not rows:
            rows = self.page.query_selector_all("table tbody tr")

        if row_index >= len(rows):
            raise IndexError(f"行索引 {row_index} 超出范围（共 {len(rows)} 行）。")

        row = rows[row_index]
        link = row.query_selector("a[data-e2e='problem-set-problem-list-link']") or row.query_selector("td a")
        if link:
            link.click()
        else:
            row.click()

        try:
            self.page.wait_for_selector(".render-markdown, .markdown-body, article, .problem-desc", timeout=5000)
        except Exception:
            self.page.wait_for_timeout(1500)

        print("[*] 题目已打开。")

    def get_problem_content(self) -> ProblemContent:
        full_text = self.page.inner_text("body")
        title = ""
        content = ""

        for selector in ["h1", '[class*="title"]', ".ant-typography"]:
            element = self.page.query_selector(selector)
            if not element:
                continue
            text = element.inner_text().strip()
            if text and 3 < len(text) < 200:
                title = text
                break

        for selector in [
            ".render-markdown",
            ".markdown-body",
            '[class*="problem"][class*="desc"]',
            '[class*="description"]',
            "article",
        ]:
            element = self.page.query_selector(selector)
            if not element:
                continue
            text = element.inner_text().strip()
            if text and len(text) > 20:
                content = text
                break

        if not content:
            content = full_text

        return ProblemContent(title=title, content=content, url=self.page.url, raw_text=full_text)

    def find_code_editor_and_fill(self, code: str) -> bool:
        for editor in self.page.query_selector_all(".cm-editor"):
            if editor.query_selector(".cm-content[contenteditable='false']"):
                continue
            content = editor.query_selector(".cm-content")
            if not content:
                continue
            content.click()
            time.sleep(0.2)
            self.page.keyboard.press("Control+a")
            time.sleep(0.1)
            try:
                self.page.evaluate("text => navigator.clipboard.writeText(text)", code)
                self.page.keyboard.press("Control+v")
            except Exception:
                self.page.keyboard.insertText(code)
            time.sleep(0.3)
            print("[*] 已将代码填入 CodeMirror 编辑器。")
            return True

        textarea = self.page.query_selector("textarea.inputarea")
        if textarea:
            textarea.click()
            textarea.fill(code)
            print("[*] 已将代码填入 Monaco 文本框。")
            return True

        for textarea in self.page.query_selector_all("textarea"):
            if textarea.is_visible():
                textarea.click()
                textarea.fill(code)
                print("[*] 已将代码填入文本框。")
                return True

        return False

    def find_and_click_submit(self) -> bool:
        for selector in self._submit_button_selectors():
            button = self.page.query_selector(selector)
            if button and button.is_enabled():
                button.click()
                print("[*] 已点击提交。")
                time.sleep(2)
                return True
        return False

    def get_submit_result(self) -> str:
        time.sleep(1)
        for _ in range(5):
            for selector in [
                '[class*="result"]',
                '[class*="judge"]',
                ".ant-message",
                '[class*="submission"]',
                '[class*="status"]',
            ]:
                element = self.page.query_selector(selector)
                if not element:
                    continue
                text = element.inner_text().strip()
                if text:
                    return text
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

    def _switch_browser(self, plan: BrowserLaunchPlan, storage_state: dict | None = None) -> None:
        if self.playwright is None:
            self.playwright = sync_playwright().start()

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

        launch_kwargs = {"headless": plan.headless}
        if plan.channel:
            launch_kwargs["channel"] = plan.channel
        self.browser = self.playwright.chromium.launch(**launch_kwargs)
        context_kwargs = {"permissions": ["clipboard-read", "clipboard-write"]}
        if storage_state:
            context_kwargs["storage_state"] = storage_state
        self.context = self.browser.new_context(**context_kwargs)
        self.page = self.context.new_page()
        self.active_plan = plan

    def _open_manual_login_browser(self, plan: BrowserLaunchPlan) -> None:
        self._switch_browser(plan)
        self.goto("https://pintia.cn/auth/login", wait=1200)
        print("[*] 已打开隔离浏览器，请手动完成 PTA 登录和验证码。")
        print("[*] 登录成功并进入 PTA 后，回到终端按回车继续。输入 q 取消。")

    def _has_live_page(self) -> bool:
        if not self.page or not self.browser or not self.context:
            return False
        try:
            return not self.page.is_closed()
        except Exception:
            return False

    def _attempt_background_handoff(self, session_state: dict, visible_plan: BrowserLaunchPlan) -> bool:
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
        report = AuthAttemptReport(
            plan=plan,
            login_error_message=login_error,
            login_page_url=self.page.url,
        )
        report.dashboard_identity = self.inspect_identity(f"{config.PTA_BASE_URL}/problem-sets/dashboard", wait=1200)
        report.active_identity = self.inspect_identity(f"{config.PTA_BASE_URL}/problem-sets/active", wait=1800)
        report.profile_identity = self.inspect_identity(f"{config.PTA_BASE_URL}/settings/profile", wait=1200)

        if login_error:
            report.failure_reason = login_error
            return report

        if not report.dashboard_identity.looks_authenticated():
            report.failure_reason = "dashboard 页面未识别到有效登录态"
            return report

        if report.active_identity.has_route_level_issue():
            report.failure_reason = "active 页面将当前会话识别为 Guest 或返回“用户不存在”"
            return report

        if report.active_identity.login_button_present:
            report.failure_reason = "active 页面仍显示登录按钮"
            return report

        report.session_ok = True
        return report

    def _capture_identity(self, target_url: str) -> PageIdentity:
        markers = self.page.evaluate(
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
        cookies = self.context.cookies([config.PTA_BASE_URL]) if self.context else []
        auth_cookie_names = sorted(
            {
                cookie["name"]
                for cookie in cookies
                if "pintia.cn" in (cookie.get("domain") or "")
            }
        )
        return PageIdentity(
            target_url=target_url,
            final_url=self.page.url,
            title=self._safe_page_title(),
            login_form_present=bool(markers["loginFormPresent"]),
            login_button_present=bool(markers["loginButtonPresent"]),
            logout_entry_present=bool(markers["logoutEntryPresent"]),
            guest_marker_present=bool(markers["guestMarkerPresent"]),
            user_missing_error_present=bool(markers["userMissingErrorPresent"]),
            auth_cookie_names=auth_cookie_names,
            storage_keys=list(markers["storageKeys"]),
            error_messages=list(markers["errorMessages"]),
        )

    def _collect_problem_sets_from_current_page(self, source_url: str) -> list[ProblemSetCandidate]:
        candidates: dict[str, ProblemSetCandidate] = {}
        selectors = [
            ("menu", ['nav a[href], aside a[href], [role="menu"] a[href], [class*="menu"] a[href]']),
            ("page", ['a[href], [data-href]']),
        ]

        order = 0
        for origin, selector_group in selectors:
            for selector in selector_group:
                for item in self.page.query_selector_all(selector):
                    candidate = self._extract_problem_set_candidate(item, source_url, origin, order)
                    order += 1
                    if not candidate:
                        continue
                    existing = candidates.get(candidate.id)
                    if existing and (existing.score > candidate.score or existing.order <= candidate.order):
                        continue
                    candidates[candidate.id] = candidate

        return sorted(candidates.values(), key=lambda item: (-item.score, item.order, item.name))

    def _extract_problem_set_candidate(
        self,
        item: ElementHandle,
        source_url: str,
        origin: str,
        order: int,
    ) -> ProblemSetCandidate | None:
        href = self._normalize_site_url(
            (item.get_attribute("href") or item.get_attribute("data-href") or "").strip()
        )
        if "/problem-sets/" not in href:
            return None

        problem_set_id = href.split("/problem-sets/")[1].split("/")[0].split("?")[0]
        if problem_set_id in {"", "dashboard", "active", "all"}:
            return None

        text = item.inner_text().strip() or (item.get_attribute("title") or item.get_attribute("aria-label") or "").strip()
        name = text.replace("\n", " ").strip()
        if not name:
            return None

        context_text = self._read_candidate_context(item)
        score = self._score_problem_set_candidate(name, href, source_url, origin, context_text)
        metadata = self._derive_problem_set_metadata(name, context_text, source_url)
        return ProblemSetCandidate(
            id=problem_set_id,
            name=name,
            url=href,
            source=source_url,
            origin=origin,
            score=score,
            order=order,
            context=context_text[:160],
            course_name=metadata["course_name"],
            teacher_name=metadata["teacher_name"],
            deadline=metadata["deadline"],
            problem_count=metadata["problem_count"],
            status=metadata["status"],
        )

    def _read_candidate_context(self, item: ElementHandle) -> str:
        try:
            return str(
                item.evaluate(
                    """
                    (element) => {
                      const container = element.closest(
                        'nav, aside, [role="menu"], [class*="menu"], [class*="nav"], [class*="sidebar"], [class*="drawer"], [class*="course"], [class*="class"]'
                      );
                      return container ? (container.innerText || "") : "";
                    }
                    """
                )
            ).strip()
        except Exception:
            return ""

    def _score_problem_set_candidate(
        self,
        name: str,
        href: str,
        source_url: str,
        origin: str,
        context_text: str,
    ) -> int:
        score = 0
        source_path = urlparse(source_url).path
        haystack = " ".join([name, href, context_text]).lower()

        if source_path.startswith("/problem-sets/active"):
            score += 80
        elif source_path.startswith("/course-class"):
            score += 35
        elif source_path.startswith("/problem-sets/dashboard"):
            score += 20
        elif source_path.startswith("/dashboard"):
            score += 15
        elif source_path.startswith("/home/"):
            score += 10

        if origin == "menu":
            score += 30

        positive_keywords = ["作业", "课程", "班级", "课堂", "教学班", "考试", "练习", "实验", "assignment", "course", "class", "exam"]
        negative_keywords = ["题集广场", "推荐", "公开", "全部题集", "all problem sets", "recommend"]
        if any(keyword in haystack for keyword in positive_keywords):
            score += 20
        if any(keyword in haystack for keyword in negative_keywords):
            score -= 20
        return score

    def _derive_problem_set_metadata(
        self,
        name: str,
        context_text: str,
        source_url: str,
    ) -> dict[str, str | int | None]:
        compact = " ".join((context_text or "").split())
        deadline_match = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{2})?)", compact)
        problem_count_match = re.search(r"(\d+)\s*(?:题|道题|problems?)", compact, re.IGNORECASE)
        status = "active" if "/problem-sets/active" in source_url else "history"
        if any(keyword in compact.lower() for keyword in ["截止", "due", "deadline"]):
            status = "due"
        course_name = ""
        teacher_name = ""
        parts = [part.strip() for part in re.split(r"[|/>\-]+", compact) if part.strip()]
        if parts:
            course_name = parts[0][:80]
        if len(parts) > 1:
            teacher_name = parts[1][:80]
        if not course_name:
            course_name = name[:80]
        return {
            "course_name": course_name,
            "teacher_name": teacher_name,
            "deadline": deadline_match.group(1) if deadline_match else "",
            "problem_count": int(problem_count_match.group(1)) if problem_count_match else None,
            "status": status,
        }

    @staticmethod
    def _text_looks_accepted(text: str) -> bool:
        lower = text.lower()
        return any(
            keyword in lower
            for keyword in [
                "accepted",
                "通过",
                "正确",
                "满分",
                "100",
            ]
        )

    def _collect_all_links(self) -> list[dict[str, str]]:
        links: list[dict[str, str]] = []
        for item in self.page.query_selector_all("a[href], [data-href]"):
            href = self._normalize_site_url(
                (item.get_attribute("href") or item.get_attribute("data-href") or "").strip()
            )
            text = item.inner_text().strip() or (item.get_attribute("title") or item.get_attribute("aria-label") or "").strip()
            if not href and not text:
                continue
            links.append({"text": text.replace("\n", " ").strip()[:200], "href": href})
        return links

    def _safe_page_title(self) -> str:
        try:
            return self.page.title()
        except Exception:
            return ""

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
