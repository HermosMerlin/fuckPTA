"""Stable PTA service API for application and use-case code."""

from __future__ import annotations

from typing import Callable

from pta_client import PTAClient
from pta_models import ProblemRow, ProblemSetCandidate


class PtaServiceError(RuntimeError):
    """Raised when a PTA-side operation fails."""


class PtaService:
    def __init__(self, client_factory: Callable[[], PTAClient] = PTAClient) -> None:
        self._client_factory = client_factory
        self._client: PTAClient | None = None

    def close(self) -> None:
        if self._client is not None:
            self._client.stop()
            self._client = None

    def probe_session(self) -> tuple[str, str]:
        from config import session_status

        state = session_status()
        if state == "readable":
            return ("readable", "PTA 会话已就绪。")
        if state == "unreadable":
            return ("unreadable", "PTA 会话不可读取。")
        if state == "empty":
            return ("empty", "PTA 会话为空。")
        return ("missing", "未检测到 PTA 会话。")

    def probe_authenticated_session(self) -> tuple[str, str]:
        session_state, message = self.probe_session()
        if session_state != "readable":
            return ("expired", message)
        try:
            client = self._ensure_client()
        except Exception as exc:
            return ("failed", f"无法启动 PTA 客户端：{exc}")
        try:
            if client.has_authenticated_session():
                return ("ready", "PTA 登录状态有效。")
            ok = client.ensure_authenticated_session(force_manual_login=False)
        except Exception as exc:
            return ("failed", f"PTA 登录探测失败：{exc}")
        if ok:
            return ("ready", "PTA 登录状态有效。")
        return ("expired", "PTA 会话存在，但需要重新登录。")

    def probe_browser(self) -> tuple[str, str]:
        if self._client is None:
            return ("unavailable", "PTA 浏览器尚未启动。")
        try:
            client = self._ensure_client()
        except Exception as exc:
            return ("unavailable", f"PTA 浏览器不可用：{exc}")
        try:
            current_mode = client.current_browser_mode()
            if getattr(client, "manual_login_plan", None) is not None and current_mode != "disconnected":
                return ("visible_login", current_mode)
            mode = current_mode
        except Exception as exc:
            return ("detached", f"PTA 浏览器状态已断开：{exc}")
        if mode == "disconnected":
            return ("detached", "PTA 浏览器已断开。")
        normalized_mode = mode.lower()
        if "鏃犲ご" in mode or "headless" in normalized_mode or "hidden" in normalized_mode:
            return ("hidden", mode)
        return ("visible_login", mode)

    def open_manual_login(self) -> tuple[str, str]:
        client = self._ensure_client()
        try:
            client.begin_manual_login()
        except Exception as exc:
            raise PtaServiceError(f"打开登录浏览器失败：{exc}") from exc
        return ("logging_in", "请在浏览器中完成登录，然后回到 TUI 确认。")

    def confirm_manual_login(self) -> tuple[bool, str]:
        client = self._ensure_client()
        try:
            success = client.complete_manual_login()
        except Exception as exc:
            raise PtaServiceError(f"登录确认失败：{exc}") from exc
        if success:
            return (True, "PTA 登录已确认。")
        return (False, "PTA 登录尚未完成。")

    def fetch_problem_sets(self) -> list[ProblemSetCandidate]:
        client = self._ensure_authenticated_client()
        try:
            return client.list_problem_sets()
        except Exception as exc:
            raise PtaServiceError(f"刷新题集失败：{exc}") from exc

    def fetch_problems(self, set_id: str) -> list[ProblemRow]:
        client = self._ensure_authenticated_client()
        try:
            return client.list_problems_for_set(set_id)
        except Exception as exc:
            raise PtaServiceError(f"加载题集 {set_id} 的题目失败：{exc}") from exc

    def collect_page_samples(self, set_id: str = "", problem_url: str = "") -> dict[str, list[str]]:
        client = self._ensure_authenticated_client()
        try:
            return client.collect_page_samples(set_id=set_id, problem_url=problem_url)
        except Exception as exc:
            raise PtaServiceError(f"采集 PTA 页面样本失败：{exc}") from exc

    def workflow_client(self) -> PTAClient:
        return self._ensure_authenticated_client()

    def _ensure_client(self) -> PTAClient:
        if self._client is None:
            self._client = self._client_factory()
            self._client.start()
        return self._client

    def _ensure_authenticated_client(self) -> PTAClient:
        client = self._ensure_client()
        try:
            ok = client.ensure_authenticated_session()
        except Exception as exc:
            raise PtaServiceError(f"恢复 PTA 会话失败：{exc}") from exc
        if not ok:
            raise PtaServiceError("PTA 会话当前不可用，请先完成登录。")
        return client
