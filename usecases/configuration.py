"""Configuration save and recheck use case."""

from __future__ import annotations

from dataclasses import dataclass

from app_models import UserPreferences
from infra.config_service import ConfigService


@dataclass(slots=True)
class ConfigurationResult:
    configured: bool
    message: str
    preferences: UserPreferences


class ConfigurationUseCase:
    def __init__(self, config_service: ConfigService) -> None:
        self.config_service = config_service

    def save_api_config(
        self,
        api_key: str,
        *,
        solver_profile: str = "focused",
        queue_concurrency: int = 1,
    ) -> ConfigurationResult:
        runtime = self.config_service.save_api_key(api_key)
        current = self.config_service.load_user_preferences()
        preferences = self.config_service.save_user_preferences(
            UserPreferences(
                submission_policy=current.submission_policy,
                retry_profile=current.retry_profile,
                skip_accepted=current.skip_accepted,
                solver_mode=current.solver_mode,
                solver_profile=solver_profile,
                queue_concurrency=max(1, int(queue_concurrency or 1)),
            )
        )
        if runtime.api_key_configured:
            return ConfigurationResult(
                configured=True,
                message="API settings saved.",
                preferences=preferences,
            )
        return ConfigurationResult(
            configured=False,
            message="API key is still missing.",
            preferences=preferences,
        )

    def save_preferences(self, preferences: UserPreferences) -> ConfigurationResult:
        saved = self.config_service.save_user_preferences(preferences)
        return ConfigurationResult(
            configured=self.config_service.get_runtime_config().api_key_configured,
            message="Preferences saved.",
            preferences=saved,
        )
