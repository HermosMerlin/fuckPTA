"""Project-local secure configuration and state management."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

from dotenv import dotenv_values

import secure_storage


PTA_BASE_URL = "https://pintia.cn"


def _detect_app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


REPO_ROOT = _detect_app_root()
DATA_DIR = REPO_ROOT / ".local"
SETTINGS_PATH = DATA_DIR / "settings.json"
SECRETS_PATH = DATA_DIR / "secrets.json"
SESSION_PATH = DATA_DIR / "pta_session.json"
TASKS_DIR = DATA_DIR / "tasks"
ATTEMPTS_DIR = DATA_DIR / "attempts"
CACHE_DIR = DATA_DIR / "cache"
LOGS_DIR = DATA_DIR / "logs"

LEGACY_ENV_PATH = REPO_ROOT / ".env"
LEGACY_USER_DATA_DIR = REPO_ROOT / "user_data"
LEGACY_STATE_PATH = LEGACY_USER_DATA_DIR / "state.json"

USER_DATA_DIR = str(DATA_DIR)

_SECRET_KEYS = {"OPENAI_API_KEY"}
_LEGACY_PTA_SECRET_KEYS = {"PTA_USERNAME", "PTA_PASSWORD"}
_DEFAULT_SETTINGS: dict[str, Any] = {
    "OPENAI_BASE_URL": "https://api.deepseek.com",
    "OPENAI_MODEL": "deepseek-v4-flash",
    "BROWSER_HEADLESS": False,
    "BROWSER_HIDE_AFTER_LOGIN": True,
    "BROWSER_CHANNEL": "",
    "USER_PREFERENCES": {
        "submission_policy": "auto_submit",
        "retry_profile": "retry_3",
        "skip_accepted": True,
        "solver_mode": "conservative",
        "solver_profile": "focused",
        "queue_concurrency": 1,
    },
}


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    ATTEMPTS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "off", ""}
    return bool(value)


def _load_settings() -> dict[str, Any]:
    _ensure_data_dir()
    if not SETTINGS_PATH.exists():
        return dict(_DEFAULT_SETTINGS)

    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(_DEFAULT_SETTINGS)

    merged = dict(_DEFAULT_SETTINGS)
    merged.update(data)
    merged_preferences = dict(_DEFAULT_SETTINGS["USER_PREFERENCES"])
    raw_preferences = data.get("USER_PREFERENCES", {})
    if isinstance(raw_preferences, dict):
        merged_preferences.update(raw_preferences)
    merged["USER_PREFERENCES"] = merged_preferences
    merged["BROWSER_HEADLESS"] = _coerce_bool(merged.get("BROWSER_HEADLESS", True))
    merged["BROWSER_HIDE_AFTER_LOGIN"] = _coerce_bool(merged.get("BROWSER_HIDE_AFTER_LOGIN", True))
    merged["BROWSER_CHANNEL"] = str(merged.get("BROWSER_CHANNEL", "") or "").strip()
    return merged


def _save_settings(settings: dict[str, Any]) -> None:
    _ensure_data_dir()
    payload = dict(settings)
    raw_preferences = settings.get("USER_PREFERENCES", {})
    merged_preferences = dict(_DEFAULT_SETTINGS["USER_PREFERENCES"])
    if isinstance(raw_preferences, dict):
        merged_preferences.update(raw_preferences)
    payload["USER_PREFERENCES"] = merged_preferences
    payload["BROWSER_HEADLESS"] = _coerce_bool(payload.get("BROWSER_HEADLESS", True))
    payload["BROWSER_HIDE_AFTER_LOGIN"] = _coerce_bool(payload.get("BROWSER_HIDE_AFTER_LOGIN", True))
    payload["BROWSER_CHANNEL"] = str(payload.get("BROWSER_CHANNEL", "") or "").strip()
    SETTINGS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_secrets() -> dict[str, str]:
    _ensure_data_dir()
    if not secure_storage.is_supported():
        raise RuntimeError(
            "This project stores local encrypted secrets with Windows DPAPI and currently supports Windows only."
        )

    try:
        data = secure_storage.load_encrypted_json(SECRETS_PATH, {})
    except FileNotFoundError:
        return {}
    except Exception:
        return {}

    return {str(k): str(v) for k, v in data.items() if v}


def _save_secrets(secrets: dict[str, str]) -> None:
    _ensure_data_dir()
    filtered = {str(k): str(v) for k, v in secrets.items() if v}
    secure_storage.save_encrypted_json(SECRETS_PATH, filtered)


def _cleanup_legacy_artifacts() -> None:
    if LEGACY_ENV_PATH.exists():
        LEGACY_ENV_PATH.unlink()

    if LEGACY_STATE_PATH.exists():
        LEGACY_STATE_PATH.unlink()

    if LEGACY_USER_DATA_DIR.exists() and not any(LEGACY_USER_DATA_DIR.iterdir()):
        LEGACY_USER_DATA_DIR.rmdir()


def _migrate_legacy_repo_data() -> None:
    needs_cleanup = False

    if LEGACY_ENV_PATH.exists():
        legacy_values = {
            key: value.strip()
            for key, value in dotenv_values(LEGACY_ENV_PATH).items()
            if isinstance(value, str) and value.strip()
        }
        if legacy_values:
            secrets = _load_secrets()
            settings = _load_settings()

            for key in _SECRET_KEYS:
                value = legacy_values.get(key, "")
                if value and value != "sk-your-deepseek-key-here":
                    secrets[key] = value

            for key in _DEFAULT_SETTINGS:
                value = legacy_values.get(key)
                if value:
                    settings[key] = _coerce_bool(value) if key == "BROWSER_HEADLESS" else value

            _save_secrets(secrets)
            _save_settings(settings)
            needs_cleanup = True

    if LEGACY_STATE_PATH.exists():
        needs_cleanup = True

    if needs_cleanup:
        _cleanup_legacy_artifacts()


def _apply_runtime_overrides(
    settings: dict[str, Any],
    secrets: dict[str, str],
) -> tuple[dict[str, Any], dict[str, str]]:
    merged_settings = dict(settings)
    merged_settings["USER_PREFERENCES"] = dict(settings.get("USER_PREFERENCES", {}))
    merged_secrets = dict(secrets)

    if os.getenv("OPENAI_BASE_URL"):
        merged_settings["OPENAI_BASE_URL"] = os.environ["OPENAI_BASE_URL"]
    if os.getenv("OPENAI_MODEL"):
        merged_settings["OPENAI_MODEL"] = os.environ["OPENAI_MODEL"]
    if os.getenv("BROWSER_HEADLESS"):
        merged_settings["BROWSER_HEADLESS"] = _coerce_bool(os.environ["BROWSER_HEADLESS"])
    if os.getenv("BROWSER_HIDE_AFTER_LOGIN"):
        merged_settings["BROWSER_HIDE_AFTER_LOGIN"] = _coerce_bool(os.environ["BROWSER_HIDE_AFTER_LOGIN"])
    if os.getenv("BROWSER_CHANNEL") is not None:
        merged_settings["BROWSER_CHANNEL"] = os.environ["BROWSER_CHANNEL"].strip()

    for key in _SECRET_KEYS:
        if os.getenv(key):
            merged_secrets[key] = os.environ[key]

    return merged_settings, merged_secrets


def load_settings_snapshot() -> dict[str, Any]:
    return _load_settings()


def save_settings_snapshot(settings: dict[str, Any]) -> None:
    _save_settings(settings)
    reload_runtime_config()


def reload_runtime_config() -> None:
    global AI_API_KEY
    global AI_BASE_URL
    global AI_MODEL
    global BROWSER_HEADLESS
    global BROWSER_HIDE_AFTER_LOGIN
    global BROWSER_CHANNEL

    settings, secrets = _apply_runtime_overrides(_load_settings(), _load_secrets())
    AI_API_KEY = secrets.get("OPENAI_API_KEY", "")
    AI_BASE_URL = settings.get("OPENAI_BASE_URL", _DEFAULT_SETTINGS["OPENAI_BASE_URL"])
    AI_MODEL = settings.get("OPENAI_MODEL", _DEFAULT_SETTINGS["OPENAI_MODEL"])
    BROWSER_HEADLESS = _coerce_bool(settings.get("BROWSER_HEADLESS", True))
    BROWSER_HIDE_AFTER_LOGIN = _coerce_bool(settings.get("BROWSER_HIDE_AFTER_LOGIN", True))
    BROWSER_CHANNEL = str(settings.get("BROWSER_CHANNEL", _DEFAULT_SETTINGS["BROWSER_CHANNEL"]) or "").strip()


def save_env(key: str, value: str | bool) -> None:
    if key in _SECRET_KEYS:
        secrets = _load_secrets()
        text = str(value).strip()
        if text:
            secrets[key] = text
        else:
            secrets.pop(key, None)
        _save_secrets(secrets)
    else:
        settings = _load_settings()
        settings[key] = _coerce_bool(value) if key in {"BROWSER_HEADLESS", "BROWSER_HIDE_AFTER_LOGIN"} else value
        _save_settings(settings)

    reload_runtime_config()


def get_user_preferences() -> dict[str, Any]:
    settings = _load_settings()
    preferences = settings.get("USER_PREFERENCES", {})
    if isinstance(preferences, dict):
        return dict(preferences)
    return dict(_DEFAULT_SETTINGS["USER_PREFERENCES"])


def save_user_preferences(preferences: dict[str, Any]) -> None:
    settings = _load_settings()
    merged = dict(_DEFAULT_SETTINGS["USER_PREFERENCES"])
    if isinstance(preferences, dict):
        merged.update(preferences)
    settings["USER_PREFERENCES"] = merged
    _save_settings(settings)
    reload_runtime_config()


def is_configured() -> bool:
    return bool(AI_API_KEY)


def describe_storage() -> str:
    return str(DATA_DIR)


def get_data_paths() -> dict[str, str]:
    _ensure_data_dir()
    return {
        "data": str(DATA_DIR),
        "settings": str(SETTINGS_PATH),
        "secrets": str(SECRETS_PATH),
        "session": str(SESSION_PATH),
        "tasks": str(TASKS_DIR),
        "attempts": str(ATTEMPTS_DIR),
        "cache": str(CACHE_DIR),
        "logs": str(LOGS_DIR),
    }


def secrets_file_exists() -> bool:
    return SECRETS_PATH.exists()


def secrets_status() -> str:
    if not SECRETS_PATH.exists():
        return "missing"

    try:
        payload = secure_storage.load_encrypted_json(SECRETS_PATH, {})
    except Exception:
        return "unreadable"

    if isinstance(payload, dict) and payload:
        return "readable"
    return "empty"


def purge_legacy_pta_credentials() -> None:
    secrets = _load_secrets()
    changed = False
    for key in _LEGACY_PTA_SECRET_KEYS:
        if key in secrets:
            secrets.pop(key, None)
            changed = True
    if changed:
        _save_secrets(secrets)
        reload_runtime_config()


def load_pta_session(default: Any = None) -> Any:
    _ensure_data_dir()
    if not secure_storage.is_supported():
        raise RuntimeError(
            "This project stores the PTA session with Windows DPAPI and currently supports Windows only."
        )

    try:
        return secure_storage.load_encrypted_json(SESSION_PATH, default)
    except FileNotFoundError:
        return default


def save_pta_session(session_payload: Any) -> None:
    _ensure_data_dir()
    secure_storage.save_encrypted_json(SESSION_PATH, session_payload)


def clear_pta_session() -> None:
    if SESSION_PATH.exists():
        SESSION_PATH.unlink()


def session_file_exists() -> bool:
    return SESSION_PATH.exists()


def session_status() -> str:
    if not SESSION_PATH.exists():
        return "missing"

    try:
        payload = secure_storage.load_encrypted_json(SESSION_PATH, {})
    except Exception:
        return "unreadable"

    if isinstance(payload, dict) and payload:
        return "readable"
    return "empty"


_migrate_legacy_repo_data()
reload_runtime_config()
