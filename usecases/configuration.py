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
    api_state: str = ""
    api_model: str = ""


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
        candidate_api_key = api_key.strip() or self.config_service.load_api_key()
        runtime = self.config_service.save_api_key(candidate_api_key)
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
                message="API 配置已保存。",
                preferences=preferences,
                api_state="ready",
                api_model=runtime.model,
            )
        return ConfigurationResult(
            configured=False,
            message="仍然缺少 API Key。",
            preferences=preferences,
            api_state="missing",
            api_model=runtime.model,
        )

    def save_preferences(self, preferences: UserPreferences) -> ConfigurationResult:
        saved = self.config_service.save_user_preferences(preferences)
        return ConfigurationResult(
            configured=self.config_service.get_runtime_config().api_key_configured,
            message="偏好设置已保存。",
            preferences=saved,
            api_state="ready" if self.config_service.get_runtime_config().api_key_configured else "missing",
            api_model=self.config_service.get_runtime_config().model,
        )
