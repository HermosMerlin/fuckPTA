"""View models shared by presenters and the Textual shell."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ListRow:
    prompt: str
    payload: object | None = None
    disabled: bool = False
    row_id: str = ""


@dataclass(slots=True)
class PendingProblemViewModel:
    set_id: str
    set_title: str
    problem_id: str = ""
    problem_label: str = ""
    problem_title: str = ""
    unresolved: bool = False


@dataclass(slots=True)
class CenterPanelViewModel:
    title: str
    rows: list[ListRow] = field(default_factory=list)


@dataclass(slots=True)
class RightPanelViewModel:
    detail_title: str
    detail_body: str
    supplement_title: str
    supplement_rows: list[ListRow] = field(default_factory=list)


@dataclass(slots=True)
class ModalViewModel:
    title: str
    body: str
    show_api_key_input: bool = False
    show_solver_profile_input: bool = False
    show_queue_concurrency_input: bool = False
