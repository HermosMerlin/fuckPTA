"""Minimal store/dispatcher that runs reducer and emits commands."""

from __future__ import annotations

from typing import Callable, Generic, TypeVar

from .actions import Action


StateT = TypeVar("StateT")


class AppDispatcher(Generic[StateT]):
    def __init__(
        self,
        state: StateT,
        reducer: Callable[[StateT, Action], tuple[StateT, list[object]]],
        command_handler: Callable[[object], None] | None = None,
    ) -> None:
        self.state = state
        self.reducer = reducer
        self.command_handler = command_handler
        self._listeners: list[Callable[[StateT, Action], None]] = []

    def subscribe(self, listener: Callable[[StateT, Action], None]) -> None:
        self._listeners.append(listener)

    def dispatch(self, action: Action) -> StateT:
        self.state, commands = self.reducer(self.state, action)
        for listener in list(self._listeners):
            listener(self.state, action)
        if self.command_handler is not None:
            for command in commands:
                self.command_handler(command)
        return self.state
