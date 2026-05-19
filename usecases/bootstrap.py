"""Bootstrap and onboarding routing decisions."""

from __future__ import annotations

from dataclasses import dataclass

from app.state import HealthState
from domain.enums import OnboardingStep, StartupPhase


@dataclass(slots=True)
class BootstrapResult:
    phase: str
    health: HealthState
    should_refresh_sets: bool = False
    message: str = ""
    onboarding_active: bool = False
    onboarding_step: str = OnboardingStep.DONE

    @property
    def startup_phase(self) -> str:
        return self.phase


class BootstrapUseCase:
    def evaluate(
        self,
        api_probe: tuple[str, str],
        pta_probe: tuple[str, str],
        *,
        model_name: str,
    ) -> BootstrapResult:
        api_state, api_message = api_probe
        pta_state, pta_message = pta_probe
        health = HealthState(
            pta_session_state=pta_state,
            pta_message=pta_message,
            api_state=api_state,
            api_message=api_message,
            model_name=model_name,
        )
        if api_state != "readable":
            return BootstrapResult(
                phase=StartupPhase.BLOCKED,
                health=health,
                message=api_message or "API key is missing.",
                onboarding_active=True,
                onboarding_step=OnboardingStep.API_CONFIG,
            )
        if pta_state != "readable":
            return BootstrapResult(
                phase=StartupPhase.BLOCKED,
                health=health,
                message=pta_message or "PTA session is not ready.",
                onboarding_active=True,
                onboarding_step=OnboardingStep.PTA_LOGIN,
            )
        return BootstrapResult(
            phase=StartupPhase.READY,
            health=health,
            should_refresh_sets=True,
            message="Ready. Refreshing problem sets.",
        )
