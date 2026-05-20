"""Bootstrap and onboarding routing decisions."""

from __future__ import annotations

from dataclasses import dataclass

from app.state import HealthState
from domain.enums import OnboardingStep, StartupPhase
from domain.presentation import ApiHealth, BrowserHealth, HealthSnapshot, PtaHealth, RuntimeHealth
from usecases.system_health import SystemHealthUseCase


@dataclass(slots=True)
class BootstrapResult:
    phase: str
    health_snapshot: HealthSnapshot
    should_refresh_sets: bool = False
    message: str = ""
    onboarding_active: bool = False
    onboarding_step: str = OnboardingStep.DONE

    @property
    def startup_phase(self) -> str:
        return self.phase

    @property
    def health(self) -> HealthState:
        return HealthState(
            pta_session_state=_legacy_pta_state(self.health_snapshot.pta.state),
            pta_message=self.health_snapshot.pta.detail,
            api_state=_legacy_api_state(self.health_snapshot.api.state),
            api_message=self.health_snapshot.api.detail,
            model_name=self.health_snapshot.api.model,
        )


class BootstrapUseCase:
    def __init__(self, health_usecase: SystemHealthUseCase | None = None) -> None:
        self.health_usecase = health_usecase

    def evaluate(
        self,
        api_probe: tuple[str, str] | None = None,
        pta_probe: tuple[str, str] | None = None,
        *,
        model_name: str = "",
    ) -> BootstrapResult:
        snapshot = self._health_snapshot(api_probe=api_probe, pta_probe=pta_probe, model_name=model_name)
        if snapshot.api.state != "ready":
            return BootstrapResult(
                phase=StartupPhase.BLOCKED,
                health_snapshot=snapshot,
                message=snapshot.api.detail or "缺少 API Key。",
                onboarding_active=True,
                onboarding_step=OnboardingStep.API_CONFIG,
            )
        if snapshot.pta.state != "ready":
            return BootstrapResult(
                phase=StartupPhase.BLOCKED,
                health_snapshot=snapshot,
                message=snapshot.pta.detail or "PTA 会话尚未就绪。",
                onboarding_active=True,
                onboarding_step=OnboardingStep.PTA_LOGIN,
            )
        return BootstrapResult(
            phase=StartupPhase.READY,
            health_snapshot=snapshot,
            should_refresh_sets=True,
            message="环境已就绪，正在刷新题集。",
        )

    def _health_snapshot(
        self,
        *,
        api_probe: tuple[str, str] | None,
        pta_probe: tuple[str, str] | None,
        model_name: str,
    ) -> HealthSnapshot:
        if self.health_usecase is not None:
            return self.health_usecase.get_health_snapshot()
        api_state, api_message = api_probe or ("missing", "缺少 API Key。")
        pta_state, pta_message = pta_probe or ("missing", "未检测到 PTA 会话。")
        return HealthSnapshot(
            api=ApiHealth(
                state=_coerce_api_state(api_state),
                label="API",
                detail=api_message,
                model=model_name,
            ),
            pta=PtaHealth(
                state=_coerce_pta_state(pta_state),
                label="PTA",
                detail=pta_message,
            ),
            browser=BrowserHealth(
                state="unavailable",
                label="浏览器不可用",
                detail="",
            ),
            runtime=RuntimeHealth(
                state="ready" if api_state == "readable" and pta_state == "readable" else "blocked",
                label="运行状态",
                detail="",
            ),
        )


def _coerce_api_state(state: str) -> str:
    return "ready" if state == "readable" else state


def _coerce_pta_state(state: str) -> str:
    return {
        "readable": "ready",
        "empty": "expired",
        "unreadable": "failed",
    }.get(state, state)


def _legacy_api_state(state: str) -> str:
    return {
        "ready": "readable",
        "failed": "unreadable",
    }.get(state, state)


def _legacy_pta_state(state: str) -> str:
    return {
        "ready": "readable",
        "expired": "empty",
        "failed": "unreadable",
    }.get(state, state)
