"""PTA authentication workflow use cases."""

from __future__ import annotations

from dataclasses import dataclass

from infra.pta_service import PtaService, PtaServiceError


@dataclass(slots=True)
class AuthResult:
    success: bool
    session_state: str
    message: str
    error_kind: str = ""
    resume_action: str | None = None


class AuthUseCase:
    def __init__(self, pta_service: PtaService) -> None:
        self.pta_service = pta_service

    def open_manual_login_browser(self, resume_action: str | None = None) -> AuthResult:
        try:
            session_state, message = self.pta_service.open_manual_login()
        except PtaServiceError as exc:
            return AuthResult(
                success=False,
                session_state="unreadable",
                message=str(exc),
                error_kind="browser_launch_failed",
                resume_action=resume_action,
            )
        return AuthResult(
            success=True,
            session_state=session_state,
            message=message,
            resume_action=resume_action,
        )

    def confirm_manual_login(self, resume_action: str | None = None) -> AuthResult:
        try:
            success, message = self.pta_service.confirm_manual_login()
        except PtaServiceError as exc:
            error_message = str(exc)
            lowered = error_message.lower()
            if "session" in lowered:
                error_kind = "session_unreadable"
            elif "probe" in lowered:
                error_kind = "auth_probe_failed"
            else:
                error_kind = "auth_probe_failed"
            return AuthResult(
                success=False,
                session_state="unreadable",
                message=error_message,
                error_kind=error_kind,
                resume_action=resume_action,
            )
        if success:
            return AuthResult(
                success=True,
                session_state="readable",
                message=message,
                resume_action=resume_action,
            )
        return AuthResult(
            success=False,
            session_state="logging_in",
            message=message,
            error_kind="login_incomplete",
            resume_action=resume_action,
        )
