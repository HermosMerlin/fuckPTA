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
            return ("readable", "PTA session ready")
        if state == "unreadable":
            return ("unreadable", "PTA session is unreadable")
        if state == "empty":
            return ("empty", "PTA session is empty")
        return ("missing", "PTA session is missing")

    def probe_authenticated_session(self) -> tuple[str, str]:
        session_state, message = self.probe_session()
        if session_state != "readable":
            return ("expired", message)
        try:
            client = self._ensure_client()
        except Exception as exc:
            return ("failed", f"PTA client could not start: {exc}")
        try:
            if client.has_authenticated_session():
                return ("ready", "PTA authenticated session is active.")
            ok = client.ensure_authenticated_session(force_manual_login=False)
        except Exception as exc:
            return ("failed", f"PTA authentication probe failed: {exc}")
        if ok:
            return ("ready", "PTA authenticated session is active.")
        return ("expired", "PTA session exists but needs login again.")

    def probe_browser(self) -> tuple[str, str]:
        if self._client is None:
            return ("unavailable", "PTA browser is not running.")
        try:
            client = self._ensure_client()
        except Exception as exc:
            return ("unavailable", f"PTA browser is unavailable: {exc}")
        try:
            if getattr(client, "manual_login_plan", None) is not None and client.current_browser_mode() != "disconnected":
                return ("visible_login", client.current_browser_mode())
            mode = client.current_browser_mode()
        except Exception as exc:
            return ("detached", f"PTA browser state is detached: {exc}")
        if mode == "disconnected":
            return ("detached", "PTA browser was disconnected.")
        normalized_mode = mode.lower()
        if "无头" in mode or "headless" in normalized_mode or "hidden" in normalized_mode:
            return ("hidden", mode)
        return ("visible_login", mode)

    def open_manual_login(self) -> tuple[str, str]:
        client = self._ensure_client()
        try:
            client.begin_manual_login()
        except Exception as exc:
            raise PtaServiceError(f"Failed to open login browser: {exc}") from exc
        return ("logging_in", "Finish login in the browser, then confirm in the TUI.")

    def confirm_manual_login(self) -> tuple[bool, str]:
        client = self._ensure_client()
        try:
            success = client.complete_manual_login()
        except Exception as exc:
            raise PtaServiceError(f"Login confirmation failed: {exc}") from exc
        if success:
            return (True, "PTA login confirmed.")
        return (False, "PTA login is not complete yet.")

    def fetch_problem_sets(self) -> list[ProblemSetCandidate]:
        client = self._ensure_authenticated_client()
        try:
            return client.list_problem_sets()
        except Exception as exc:
            raise PtaServiceError(f"Failed to refresh problem sets: {exc}") from exc

    def fetch_problems(self, set_id: str) -> list[ProblemRow]:
        client = self._ensure_authenticated_client()
        try:
            return client.list_problems_for_set(set_id)
        except Exception as exc:
            raise PtaServiceError(f"Failed to load problems for set {set_id}: {exc}") from exc

    def collect_page_samples(self, set_id: str = "", problem_url: str = "") -> dict[str, list[str]]:
        client = self._ensure_authenticated_client()
        try:
            return client.collect_page_samples(set_id=set_id, problem_url=problem_url)
        except Exception as exc:
            raise PtaServiceError(f"Failed to collect PTA page samples: {exc}") from exc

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
            raise PtaServiceError(f"Failed to restore PTA session: {exc}") from exc
        if not ok:
            raise PtaServiceError("PTA session is not usable. Complete login first.")
        return client
