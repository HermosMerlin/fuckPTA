"""Threaded command runner with explicit per-group concurrency controls."""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Callable, Iterable


@dataclass(slots=True)
class _GroupExecutionControl:
    limit: int
    semaphore: threading.Semaphore
    serial_lock: threading.Lock


class BackgroundRunner:
    def __init__(self) -> None:
        self._groups: dict[str, _GroupExecutionControl] = {}
        self._group_guard = threading.Lock()
        self._threads: list[threading.Thread] = []

    def submit(
        self,
        group: str,
        work: Callable[[], Iterable[object] | object | None],
        post_result: Callable[[object], None],
        *,
        concurrency: int = 1,
    ) -> None:
        control = self._control_for(group, max(1, concurrency))

        def run() -> None:
            with control.semaphore:
                with control.serial_lock if control.limit == 1 else _NoopContext():
                    result = work()
                    if result is None:
                        return
                    if isinstance(result, (list, tuple)):
                        for item in result:
                            post_result(item)
                        return
                    post_result(result)

        thread = threading.Thread(target=run, daemon=True)
        self._threads.append(thread)
        thread.start()

    def _control_for(self, group: str, limit: int) -> _GroupExecutionControl:
        with self._group_guard:
            control = self._groups.get(group)
            if control is None or control.limit != limit:
                control = _GroupExecutionControl(
                    limit=limit,
                    semaphore=threading.Semaphore(limit),
                    serial_lock=threading.Lock(),
                )
                self._groups[group] = control
            return control


class _NoopContext:
    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False
