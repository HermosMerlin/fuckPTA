"""Configuration and local-secret access behind a service boundary."""

from __future__ import annotations

from dataclasses import asdict
from dataclasses import dataclass
from typing import Any

import config
from app_models import UserPreferences


@dataclass(slots=True)
class RuntimeConfig:
    api_key_configured: bool
    api_key_masked: str
    base_url: str
    model: str
    session_status: str
    secrets_status: str


class ConfigService:
    def load_api_key(self) -> str:
        return config.AI_API_KEY or ""

    def get_runtime_config(self) -> RuntimeConfig:
        api_key = config.AI_API_KEY or ""
        return RuntimeConfig(
            api_key_configured=bool(api_key),
            api_key_masked=f"***{api_key[-4:]}" if api_key else "",
            base_url=config.AI_BASE_URL,
            model=config.AI_MODEL,
            session_status=config.session_status(),
            secrets_status=config.secrets_status(),
        )

    def save_api_key(self, api_key: str) -> RuntimeConfig:
        config.save_env("OPENAI_API_KEY", api_key.strip())
        return self.get_runtime_config()

    def load_user_preferences(self) -> UserPreferences:
        return UserPreferences.from_dict(config.get_user_preferences())

    def save_user_preferences(self, preferences: UserPreferences) -> UserPreferences:
        normalized = preferences.normalized()
        config.save_user_preferences(asdict(normalized))
        return normalized

    def session_status(self) -> str:
        return config.session_status()

    def secrets_status(self) -> str:
        return config.secrets_status()

    def is_configured(self) -> bool:
        return config.is_configured()

    def describe_storage(self) -> str:
        return config.describe_storage()

    def get_data_paths(self) -> dict[str, str]:
        return config.get_data_paths()

    def load_pta_session(self, default: Any = None) -> Any:
        return config.load_pta_session(default)

    def save_pta_session(self, payload: Any) -> None:
        config.save_pta_session(payload)
