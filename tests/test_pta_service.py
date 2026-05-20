from __future__ import annotations

import threading
import unittest

from infra.pta_service import PtaService
from pta_models import ManualLoginOutcome


class ThreadBoundFakeClient:
    def __init__(self) -> None:
        self.owner_thread_id: int | None = None
        self.touched_thread_ids: list[int] = []
        self.start_calls = 0
        self.stop_calls = 0
        self.begin_calls = 0
        self.confirm_calls = 0
        self.ensure_calls = 0
        self.manual_login_plan = None

    def _check_thread(self) -> None:
        thread_id = threading.get_ident()
        self.touched_thread_ids.append(thread_id)
        if self.owner_thread_id is None:
            self.owner_thread_id = thread_id
            return
        if self.owner_thread_id != thread_id:
            raise RuntimeError("cannot switch to a different thread")

    def start(self) -> None:
        self._check_thread()
        self.start_calls += 1

    def stop(self) -> None:
        self._check_thread()
        self.stop_calls += 1

    def has_authenticated_session(self) -> bool:
        self._check_thread()
        return True

    def ensure_authenticated_session(self, force_manual_login: bool = True) -> bool:
        self._check_thread()
        self.ensure_calls += 1
        return True

    def current_browser_mode(self) -> str:
        self._check_thread()
        return "chromium / headed"

    def begin_manual_login(self) -> ManualLoginOutcome:
        self._check_thread()
        self.begin_calls += 1
        self.manual_login_plan = object()
        return ManualLoginOutcome(
            success=True,
            state="logging_in",
            message="browser opened",
            browser_state="visible_login",
            browser_label="chromium / headed",
            next_action="confirm_login",
            interrupts_workflow=True,
            can_resume_client=False,
        )

    def complete_manual_login(self) -> ManualLoginOutcome:
        self._check_thread()
        self.confirm_calls += 1
        return ManualLoginOutcome(
            success=True,
            state="ready",
            message="login confirmed",
            browser_state="visible_login",
            browser_label="chromium / headed",
            next_action="none",
            interrupts_workflow=False,
            can_resume_client=True,
        )

    def echo_thread(self, label: str) -> tuple[int | None, str]:
        self._check_thread()
        return (self.owner_thread_id, label)


class PtaServiceThreadingTests(unittest.TestCase):
    def test_manual_login_flow_reuses_single_worker_thread(self) -> None:
        client = ThreadBoundFakeClient()
        service = PtaService(client_factory=lambda: client)
        caller_thread_ids: list[int] = []
        results: list[ManualLoginOutcome] = []
        errors: list[BaseException] = []

        def invoke(work) -> None:
            caller_thread_ids.append(threading.get_ident())
            try:
                results.append(work())
            except BaseException as exc:  # pragma: no cover - assertion path records failures
                errors.append(exc)

        try:
            open_thread = threading.Thread(target=lambda: invoke(service.open_manual_login))
            confirm_thread = threading.Thread(target=lambda: invoke(service.confirm_manual_login))
            open_thread.start()
            open_thread.join()
            confirm_thread.start()
            confirm_thread.join()

            self.assertFalse(errors)
            self.assertEqual([outcome.state for outcome in results], ["logging_in", "ready"])
            self.assertEqual(client.start_calls, 1)
            self.assertEqual(client.begin_calls, 1)
            self.assertEqual(client.confirm_calls, 1)
            self.assertIsNotNone(client.owner_thread_id)
            self.assertEqual({client.owner_thread_id}, set(client.touched_thread_ids))
            for caller_thread_id in caller_thread_ids:
                self.assertNotEqual(caller_thread_id, client.owner_thread_id)
        finally:
            service.close()

    def test_workflow_client_proxy_marshals_calls_back_to_worker_thread(self) -> None:
        client = ThreadBoundFakeClient()
        service = PtaService(client_factory=lambda: client)
        caller_thread_ids: list[int] = []
        results: list[tuple[int | None, str]] = []

        try:
            workflow_client = service.workflow_client()

            def invoke(label: str) -> None:
                caller_thread_ids.append(threading.get_ident())
                results.append(workflow_client.echo_thread(label))

            left = threading.Thread(target=lambda: invoke("left"))
            right = threading.Thread(target=lambda: invoke("right"))
            left.start()
            right.start()
            left.join()
            right.join()

            self.assertEqual(sorted(label for _, label in results), ["left", "right"])
            self.assertEqual({client.owner_thread_id}, {thread_id for thread_id, _ in results})
            for caller_thread_id in caller_thread_ids:
                self.assertNotEqual(caller_thread_id, client.owner_thread_id)
        finally:
            service.close()


if __name__ == "__main__":
    unittest.main()
