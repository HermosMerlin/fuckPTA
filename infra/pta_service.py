"""Stable PTA service API for application and use-case code."""

from __future__ import annotations

from dataclasses import dataclass, field
from queue import Queue
import threading
from typing import Any, Callable, TypeVar

from pta_client import PTAClient
from pta_models import ManualLoginOutcome, ProblemRow, ProblemSetCandidate

T = TypeVar("T")
_STOP_WORKER = object()


class PtaServiceError(RuntimeError):
    """Raised when a PTA-side operation fails."""


@dataclass(slots=True)
class _WorkerCall:
    func: Callable[[], Any]
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: BaseException | None = None


class _ThreadBoundClientProxy:
    def __init__(self, service: "PtaService", client_getter: Callable[[], PTAClient]) -> None:
        self._service = service
        self._client_getter = client_getter

    def __getattr__(self, name: str) -> Any:
        value = self._service._run_on_worker(lambda: getattr(self._client_getter(), name))
        if callable(value):

            def call(*args: Any, **kwargs: Any) -> Any:
                return self._service._run_on_worker(
                    lambda: getattr(self._client_getter(), name)(*args, **kwargs)
                )

            return call
        return value


class PtaService:
    def __init__(self, client_factory: Callable[[], PTAClient] = PTAClient) -> None:
        self._client_factory = client_factory
        self._client: PTAClient | None = None
        self._worker_guard = threading.Lock()
        self._worker_queue: Queue[object] | None = None
        self._worker_thread: threading.Thread | None = None
        self._worker_ready = threading.Event()
        self._worker_ident: int | None = None

    def close(self) -> None:
        thread: threading.Thread | None = None
        worker_queue: Queue[object] | None = None
        if self._worker_thread is None:
            return
        try:
            self._run_on_worker(self._close_client_on_worker)
        finally:
            with self._worker_guard:
                thread = self._worker_thread
                worker_queue = self._worker_queue
                self._worker_thread = None
                self._worker_queue = None
                self._worker_ident = None
                self._worker_ready = threading.Event()
            if worker_queue is not None:
                worker_queue.put(_STOP_WORKER)
            if thread is not None and thread.is_alive():
                thread.join(timeout=2)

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
        return self._run_on_worker(self._probe_authenticated_session_on_worker)

    def probe_browser(self) -> tuple[str, str]:
        if self._client is None:
            return ("unavailable", "PTA 浏览器尚未启动。")
        return self._run_on_worker(self._probe_browser_on_worker)

    def open_manual_login(self) -> ManualLoginOutcome:
        try:
            return self._run_on_worker(self._open_manual_login_on_worker)
        except Exception as exc:
            raise PtaServiceError(f"打开登录浏览器失败：{exc}") from exc

    def confirm_manual_login(self) -> ManualLoginOutcome:
        try:
            return self._run_on_worker(self._confirm_manual_login_on_worker)
        except Exception as exc:
            raise PtaServiceError(f"登录确认失败：{exc}") from exc

    def fetch_problem_sets(self) -> list[ProblemSetCandidate]:
        try:
            return self._run_on_worker(lambda: self._ensure_authenticated_client().list_problem_sets())
        except Exception as exc:
            raise PtaServiceError(f"刷新题集失败：{exc}") from exc

    def fetch_problems(self, set_id: str) -> list[ProblemRow]:
        try:
            return self._run_on_worker(lambda: self._ensure_authenticated_client().list_problems_for_set(set_id))
        except Exception as exc:
            raise PtaServiceError(f"加载题集 {set_id} 的题目失败：{exc}") from exc

    def collect_page_samples(self, set_id: str = "", problem_url: str = "") -> dict[str, list[str]]:
        try:
            return self._run_on_worker(
                lambda: self._ensure_authenticated_client().collect_page_samples(
                    set_id=set_id,
                    problem_url=problem_url,
                )
            )
        except Exception as exc:
            raise PtaServiceError(f"采集 PTA 页面样本失败：{exc}") from exc

    def workflow_client(self) -> Any:
        self._run_on_worker(self._ensure_authenticated_client)
        return _ThreadBoundClientProxy(self, self._ensure_client)

    def _ensure_worker(self) -> None:
        ready = None
        with self._worker_guard:
            if self._worker_thread is None or not self._worker_thread.is_alive():
                self._worker_queue = Queue()
                self._worker_ready = threading.Event()
                self._worker_thread = threading.Thread(
                    target=self._worker_loop,
                    name="PtaServiceWorker",
                    daemon=True,
                )
                self._worker_thread.start()
            ready = self._worker_ready
        if ready is not None:
            ready.wait()

    def _worker_loop(self) -> None:
        worker_queue = self._worker_queue
        if worker_queue is None:
            return
        self._worker_ident = threading.get_ident()
        self._worker_ready.set()
        while True:
            call = worker_queue.get()
            if call is _STOP_WORKER:
                return
            assert isinstance(call, _WorkerCall)
            try:
                call.result = call.func()
            except BaseException as exc:  # pragma: no cover - surfaced to caller
                call.error = exc
            finally:
                call.done.set()

    def _run_on_worker(self, func: Callable[[], T]) -> T:
        self._ensure_worker()
        if threading.get_ident() == self._worker_ident:
            return func()
        worker_queue = self._worker_queue
        if worker_queue is None:
            raise RuntimeError("PTA service worker is not available.")
        call = _WorkerCall(func=func)
        worker_queue.put(call)
        call.done.wait()
        if call.error is not None:
            raise call.error
        return call.result

    def _probe_authenticated_session_on_worker(self) -> tuple[str, str]:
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

    def _probe_browser_on_worker(self) -> tuple[str, str]:
        if self._client is None:
            return ("unavailable", "PTA 浏览器尚未启动。")
        try:
            current_mode = self._ensure_client().current_browser_mode()
            if getattr(self._client, "manual_login_plan", None) is not None and current_mode != "disconnected":
                return ("visible_login", current_mode)
            mode = current_mode
        except Exception as exc:
            return ("detached", f"PTA 浏览器状态已断开：{exc}")
        if mode == "disconnected":
            return ("detached", "PTA 浏览器已断开。")
        normalized_mode = mode.lower()
        if "headless" in normalized_mode or "hidden" in normalized_mode:
            return ("hidden", mode)
        return ("visible_login", mode)

    def _open_manual_login_on_worker(self) -> ManualLoginOutcome:
        return self._ensure_client().begin_manual_login()

    def _confirm_manual_login_on_worker(self) -> ManualLoginOutcome:
        return self._ensure_client().complete_manual_login()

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

    def _close_client_on_worker(self) -> None:
        if self._client is None:
            return
        self._client.stop()
        self._client = None
