"""Main entrypoint for FuckPTA."""

from __future__ import annotations

import importlib
import importlib.util
import os
from pathlib import Path
import shutil
import sys

os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def configure_stdio() -> None:
    for stream_name in ("stdout", "stderr", "stdin"):
        stream = getattr(sys, stream_name, None)
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def _exit_missing_dependency(module_name: str) -> None:
    print(f"[!] Missing Python dependency: {module_name}")
    print("[*] Use `run.bat` on Windows to bootstrap Python, dependencies, and Playwright.")
    raise SystemExit(1)


def _load_config():
    try:
        import config as cfg
    except ModuleNotFoundError as exc:
        _exit_missing_dependency(exc.name or "config")
    return cfg


def _load_pta_client_class():
    try:
        from pta_client import PTAClient
    except ModuleNotFoundError as exc:
        _exit_missing_dependency(exc.name or "pta_client")
    return PTAClient


def _load_app_shell():
    try:
        from tui import AppShell
    except ModuleNotFoundError as exc:
        _exit_missing_dependency(exc.name or "tui")
    return AppShell


def _bool_label(value: bool) -> str:
    return "on" if value else "off"


def do_setup() -> None:
    cfg = _load_config()
    PTAClient = _load_pta_client_class()

    print("\n" + "=" * 64)
    print("FuckPTA setup")
    print("=" * 64)
    print(f"Storage: {cfg.describe_storage()}")
    print("Secrets are stored with Windows DPAPI.")
    print("PTA account passwords are not stored. Only an encrypted session is kept.")

    if cfg.AI_API_KEY:
        print(f"Current API key: ***{cfg.AI_API_KEY[-4:]}")
        keep = input("Keep current API key? [Y/n] ").strip().lower()
        if keep in {"n", "no"}:
            cfg.save_env("OPENAI_API_KEY", input("New API key: ").strip())
    else:
        cfg.save_env("OPENAI_API_KEY", input("API key: ").strip())

    base_url = input(f"Base URL [{cfg.AI_BASE_URL}]: ").strip()
    if base_url:
        cfg.save_env("OPENAI_BASE_URL", base_url)

    model = input(f"Model [{cfg.AI_MODEL}]: ").strip()
    if model:
        cfg.save_env("OPENAI_MODEL", model)

    browser_pref = input(
        f"Keep browser visible after login? [{'Y' if not cfg.BROWSER_HIDE_AFTER_LOGIN else 'n'}]: "
    ).strip().lower()
    keep_visible = browser_pref in {"y", "yes"} if browser_pref else not cfg.BROWSER_HIDE_AFTER_LOGIN
    cfg.save_env("BROWSER_HIDE_AFTER_LOGIN", not keep_visible)

    if not cfg.is_configured():
        print("[!] Setup is incomplete. An API key is required.")
        return

    login_now = input("Open PTA login now and save the session? [Y/n] ").strip().lower()
    if login_now in {"n", "no"}:
        print("[*] AI settings were saved. PTA login will be requested when needed.")
        return

    print("[*] Opening an isolated browser for manual PTA login...")
    try:
        with PTAClient() as client:
            if client.ensure_authenticated_session(force_manual_login=True):
                print("[OK] PTA session saved.")
            else:
                print("[FAIL] PTA session was not captured.")
    except Exception as exc:
        print(f"[FAIL] Setup failed: {exc}")


def do_config() -> None:
    cfg = _load_config()
    preferences = cfg.get_user_preferences()
    paths = cfg.get_data_paths()

    print("\nCurrent configuration")
    print(f"  storage: {cfg.describe_storage()}")
    print(f"  secrets: {cfg.secrets_status()}")
    print(f"  session: {cfg.session_status()}")
    print(f"  model:   {cfg.AI_MODEL}")
    print(f"  base:    {cfg.AI_BASE_URL}")
    print(f"  api key: {'***' + cfg.AI_API_KEY[-4:] if cfg.AI_API_KEY else 'missing'}")
    print(f"  headless: {_bool_label(cfg.BROWSER_HEADLESS)}")
    print(f"  hide after login: {_bool_label(cfg.BROWSER_HIDE_AFTER_LOGIN)}")
    print(f"  browser channel: {cfg.BROWSER_CHANNEL or 'chromium auto'}")
    print(f"  submission policy: {preferences.get('submission_policy', 'review_required')}")
    print(f"  auto retry: {preferences.get('auto_retry_enabled', True)} / max {preferences.get('max_retries', 3)}")
    print(f"  solver mode: {preferences.get('solver_mode', 'conservative')}")
    print(f"  tasks dir: {paths['tasks']}")
    print(f"  attempts dir: {paths['attempts']}")
    print(f"  logs dir: {paths['logs']}")


def do_run() -> None:
    cfg = _load_config()
    if not cfg.is_configured():
        print("[!] AI configuration is incomplete. Entering setup first.")
        do_setup()
        importlib.reload(cfg)
        if not cfg.is_configured():
            return
    AppShell = _load_app_shell()
    AppShell().run(mouse=False)


def do_doctor() -> None:
    print("\nEnvironment check")
    print(f"  OS:      {os.name} / {sys.platform}")
    print(f"  Python:  {sys.version.split()[0]}")
    print(f"  cwd:     {os.getcwd()}")

    required_modules = ["dotenv", "openai", "playwright", "textual"]
    missing = []
    for name in required_modules:
        try:
            importlib.import_module(name)
        except Exception:
            missing.append(name)
    print(f"  modules: {'missing -> ' + ', '.join(missing) if missing else 'ok'}")

    cfg = _load_config()
    print(f"  storage: {cfg.describe_storage()}")
    print(f"  secrets: {cfg.secrets_status()}")
    print(f"  session: {cfg.session_status()}")
    print(f"  configured: {cfg.is_configured()}")
    print(f"  model: {cfg.AI_MODEL}")
    print(f"  hide after login: {_bool_label(cfg.BROWSER_HIDE_AFTER_LOGIN)}")

    if importlib.util.find_spec("playwright") is None:
        print("  browser runtime: playwright not installed")
        return

    try:
        from playwright.sync_api import sync_playwright

        playwright = sync_playwright().start()
        browser = None
        mode = "unavailable"
        try:
            browser = playwright.chromium.launch(headless=True)
            mode = "chromium"
        except Exception:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            mode = "msedge"
        browser.close()
        playwright.stop()
        print(f"  browser runtime: {mode}")
    except Exception as exc:
        print(f"  browser runtime: unavailable ({exc})")


def do_inspect_active() -> None:
    PTAClient = _load_pta_client_class()
    try:
        with PTAClient() as client:
            print("[*] Restoring PTA session...")
            if not client.ensure_authenticated_session():
                print("[!] PTA session is not available.")
                return
            summary = client.inspect_problem_set_page("/problem-sets/active")
            print("[*] Page inspection captured.")
            print(f"  title: {summary.title}")
            print(f"  final url: {summary.final_url}")
            print(f"  candidates: {len(summary.problem_set_candidates)}")
            print(f"  html: {summary.html_path}")
            print(f"  text: {summary.text_path}")
            print(f"  screenshot: {summary.screenshot_path}")
            print(f"  json: {summary.json_path}")
    except Exception as exc:
        print(f"[!] Active page inspection failed: {exc}")


def do_reset() -> None:
    cfg = _load_config()
    data_dir = Path(cfg.describe_storage())
    print(f"[!] This will remove local encrypted settings and task history from: {data_dir}")
    confirm = input("Type `reset` to continue: ").strip().lower()
    if confirm != "reset":
        print("[*] Reset cancelled.")
        return

    if data_dir.exists():
        shutil.rmtree(data_dir)
        print("[*] Local state removed.")
    else:
        print("[*] No local state directory was found.")


def main() -> None:
    configure_stdio()
    commands = {"setup", "run", "config", "doctor", "inspect-active", "reset"}
    command = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in commands else "run"

    if command == "setup":
        do_setup()
    elif command == "config":
        do_config()
    elif command == "doctor":
        do_doctor()
    elif command == "inspect-active":
        do_inspect_active()
    elif command == "reset":
        do_reset()
    else:
        do_run()


if __name__ == "__main__":
    main()
