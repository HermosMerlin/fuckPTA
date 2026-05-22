"""View models shared by presenters and the Textual shell."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class StyledPrompt(str):
    """String-compatible prompt with a richer Textual visual."""

    visual: object

    def __new__(cls, plain: str, visual: object) -> "StyledPrompt":
        prompt = str.__new__(cls, plain)
        prompt.visual = visual
        return prompt

    def visualize(self) -> object:
        return self.visual


@dataclass(slots=True)
class ListRow:
    prompt: str
    payload: object | None = None
    disabled: bool = False
    row_id: str = ""


@dataclass(slots=True)
class CenterPanelViewModel:
    title: str
    rows: list[ListRow] = field(default_factory=list)
    step_title: str = ""
    step_subtitle: str = ""
    footer_summary: str = ""
    is_loading_screen: bool = False
    preferred_index: int = 0


@dataclass(slots=True)
class RightPanelViewModel:
    detail_title: str
    detail_body: str
    supplement_title: str
    supplement_rows: list[ListRow] = field(default_factory=list)
    status_title: str = ""
    status_body: str = ""


@dataclass(slots=True)
class StepHeaderViewModel:
    title: str
    subtitle: str = ""
    progress_label: str = ""


@dataclass(slots=True)
class ModalViewModel:
    title: str
    body: str
    show_api_key_input: bool = False
    show_solver_profile_input: bool = False
    show_queue_concurrency_input: bool = False
    hint: str = ""
    input_ids: tuple[str, ...] = ()


def read_value(source: object | None, *names: str, default: Any = None) -> Any:
    if source is None:
        return default
    for name in names:
        if isinstance(source, dict):
            if name in source and source[name] is not None:
                return source[name]
            continue
        try:
            value = getattr(source, name)
        except AttributeError:
            continue
        if value is not None:
            return value
    return default


def read_items(source: object | None, *names: str) -> list[object]:
    value = read_value(source, *names, default=None)
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def read_text_block(source: object | None, *names: str) -> str:
    value = read_value(source, *names, default=None)
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        parts = [str(item) for item in value if str(item).strip()]
        return "\n".join(parts)
    return str(value)


def select_health_snapshot(state) -> object | None:
    return getattr(getattr(state, "ui", None), "health_snapshot", None)


def select_problem_set_cards(state) -> list[object] | None:
    cards = getattr(getattr(state, "data", None), "problem_set_cards", None)
    return cards if isinstance(cards, list) else None


def select_queue_snapshot(state) -> object | None:
    return getattr(getattr(state, "queue", None), "snapshot", None)


def select_queue_current_index(state) -> int | None:
    task = getattr(getattr(state, "queue", None), "current_task", None)
    if task is not None:
        return max(0, int(getattr(task, "current_index", 0)))

    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        current = read_value(snapshot, "current", default=None)
        current_item_id = str(read_value(current, "item_id", default="") or "")
        items = read_items(snapshot, "items")
        if current_item_id:
            for index, item in enumerate(items):
                if str(read_value(item, "item_id", default="")) == current_item_id:
                    return index
        for index, item in enumerate(items):
            if bool(read_value(item, "is_current", default=False)):
                return index
        return 0 if items else None

    return None


def select_queue_lifecycle(state) -> str:
    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        return str(read_value(snapshot, "lifecycle", default="") or "")
    task = getattr(getattr(state, "queue", None), "current_task", None)
    if task is None:
        return ""
    return str(getattr(task, "status", "") or "")


def select_ui_error(state) -> object | None:
    return getattr(getattr(state, "errors", None), "ui_error", None)


def select_hint_snapshot(state) -> object | None:
    return getattr(getattr(state, "ui", None), "hint_snapshot", None)
