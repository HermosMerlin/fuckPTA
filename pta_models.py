"""PTA 自动化流程使用的数据模型。"""

from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar


def dataclass_to_dict(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    if isinstance(value, list):
        return [dataclass_to_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: dataclass_to_dict(item) for key, item in value.items()}
    return value


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass(slots=True)
class BrowserLaunchPlan:
    name: str
    channel: str = ""
    headless: bool = False
    reason: str = ""

    @property
    def browser_name(self) -> str:
        return self.channel or "chromium"

    @property
    def label(self) -> str:
        mode = "无头" if self.headless else "有界面"
        return f"{self.browser_name} / {mode}"


@dataclass(slots=True)
class PageIdentity:
    target_url: str
    final_url: str
    title: str
    login_form_present: bool = False
    login_button_present: bool = False
    logout_entry_present: bool = False
    guest_marker_present: bool = False
    user_missing_error_present: bool = False
    auth_cookie_names: list[str] = field(default_factory=list)
    storage_keys: list[str] = field(default_factory=list)
    error_messages: list[str] = field(default_factory=list)

    @property
    def auth_cookie_count(self) -> int:
        return len(self.auth_cookie_names)

    def looks_authenticated(self) -> bool:
        if self.login_form_present or self.login_button_present:
            return False
        if self.guest_marker_present or self.user_missing_error_present:
            return False
        return self.logout_entry_present or self.auth_cookie_count > 0

    def has_route_level_issue(self) -> bool:
        return self.user_missing_error_present or self.guest_marker_present


@dataclass(slots=True)
class AuthAttemptReport:
    plan: BrowserLaunchPlan
    login_error_message: str = ""
    login_page_url: str = ""
    dashboard_identity: PageIdentity | None = None
    active_identity: PageIdentity | None = None
    profile_identity: PageIdentity | None = None
    session_ok: bool = False
    failure_kind: str = ""
    failure_reason: str = ""


@dataclass(slots=True)
class ManualLoginOutcome:
    success: bool
    state: str
    message: str
    error_kind: str = ""
    session_state: str = ""
    browser_state: str = "unavailable"
    browser_label: str = ""
    resume_action: str = ""
    next_action: str = "none"
    interrupts_workflow: bool = True
    can_resume_client: bool = False


@dataclass(slots=True)
class ProblemSetCandidate:
    id: str
    name: str
    url: str
    source: str
    origin: str
    score: int
    order: int
    context: str = ""
    course_name: str = ""
    teacher_name: str = ""
    deadline: str = ""
    problem_count: int | None = None
    status: str = "unknown"


@dataclass(slots=True)
class ProblemTypeOption:
    name: str
    url: str


@dataclass(slots=True)
class ProblemRow:
    label: str
    title: str
    row_index: int
    url: str = ""
    status_text: str = ""
    accepted: bool = False


@dataclass(slots=True)
class ProblemContent:
    title: str
    content: str
    url: str
    raw_text: str


@dataclass(slots=True)
class PageLink:
    text: str
    href: str


@dataclass(slots=True)
class CapturedPageSnapshot:
    page_kind: ClassVar[str] = "page"
    target_url: str
    final_url: str
    title: str
    captured_at: str = field(default_factory=now_iso)
    html: str = ""
    body_text: str = ""
    links: list[PageLink] = field(default_factory=list)
    html_path: str = ""
    text_path: str = ""
    screenshot_path: str = ""
    json_path: str = ""
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ProblemSetPageSnapshot(CapturedPageSnapshot):
    page_kind: ClassVar[str] = "problem_set"


@dataclass(slots=True)
class ProblemTableSnapshot(CapturedPageSnapshot):
    page_kind: ClassVar[str] = "problem_table"


@dataclass(slots=True)
class ProblemTypePageSnapshot(CapturedPageSnapshot):
    page_kind: ClassVar[str] = "problem_type"


@dataclass(slots=True)
class ProblemStatementSnapshot(CapturedPageSnapshot):
    page_kind: ClassVar[str] = "problem_statement"


@dataclass(slots=True)
class SubmissionResultSnapshot(CapturedPageSnapshot):
    page_kind: ClassVar[str] = "submission_result"
    result_regions: list[str] = field(default_factory=list)


@dataclass(slots=True)
class SubmissionVerdict:
    kind: str
    raw_text: str
    summary: str
    matched_rules: list[str] = field(default_factory=list)
    accepted: bool = False


@dataclass(slots=True)
class ProblemSetScanRecord:
    page: str
    final_url: str
    title: str
    identity: PageIdentity
    problem_sets: list[ProblemSetCandidate] = field(default_factory=list)
    intermediate_links: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PageInspectionResult:
    target_url: str
    final_url: str
    title: str
    identity: PageIdentity
    problem_set_candidates: list[ProblemSetCandidate] = field(default_factory=list)
    all_links: list[dict[str, str]] = field(default_factory=list)
    html_path: str = ""
    text_path: str = ""
    screenshot_path: str = ""
    json_path: str = ""
