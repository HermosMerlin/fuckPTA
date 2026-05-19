"""Minimal store/dispatcher that runs reducer and emits commands."""

from __future__ import annotations

from typing import Callable

from .actions import Action


class AppDispatcher:
    def __init__(
        self,
        state,
        reducer: Callable[[object, Action], tuple[object, list[object]]],
        command_handler: Callable[[object], None] | None = None,
    ) -> None:
        self.state = state
        self.reducer = reducer
        self.command_handler = command_handler
        self._listeners: list[Callable[[object, Action], None]] = []

    def subscribe(self, listener: Callable[[object, Action], None]) -> None:
        self._listeners.append(listener)

    def dispatch(self, action: Action) -> object:
        self.state, commands = self.reducer(self.state, action)
        for listener in list(self._listeners):
            listener(self.state, action)
        if self.command_handler is not None:
            for command in commands:
                self.command_handler(command)
        return self.state
