"""
PTA 自动助手

用法:
    python main.py
    python main.py setup
    python main.py config
    python main.py doctor
    python main.py inspect-active
    python main.py reset
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import shutil
import sys
from urllib.parse import urlparse

from pta_models import ProblemRow, ProblemSetCandidate, ProblemTypeOption

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

PROBLEM_TYPE_KEYWORDS = [
    "函数",
    "编程",
    "选择",
    "判断",
    "填空",
    "Programming",
    "Function",
]


def _secret_status_label(status: str) -> str:
    mapping = {
        "missing": "缺失",
        "readable": "可读取",
        "unreadable": "无法解密",
        "empty": "为空",
    }
    return mapping.get(status, status)


def _browser_pref_label(channel: str) -> str:
    if not channel:
        return "优先使用 Playwright 自带 Chromium，失败时回退到系统 Edge"
    if channel == "msedge":
        return "系统 Edge（msedge）"
    return channel


def _browser_mode_label(mode: str) -> str:
    if mode == "chromium":
        return "Playwright 自带 Chromium"
    if mode == "msedge":
        return "系统 Edge"
    return mode


def _problem_set_source_label(source_url: str) -> str:
    if not source_url:
        return "未知来源"

    path = urlparse(source_url).path
    if path.startswith("/course-class"):
        return "课程/作业页"
    if path.startswith("/problem-sets/dashboard"):
        return "题集首页"
    if path.startswith("/problem-sets/active"):
        return "进行中题集"
    if path.startswith("/problem-sets/all"):
        return "全部题集"
    if path:
        return path
    return source_url


def _prompt_index(count: int, label: str) -> int | None:
    choice = input(f"\n选择{label} (0-{count - 1})：").strip()
    if not choice.isdigit():
        return None
    selected_index = int(choice)
    if selected_index >= count:
        return None
    return selected_index


def _print_problem_sets(problem_sets: list[ProblemSetCandidate]) -> None:
    print(f"\n{'=' * 56}")
    for index, item in enumerate(problem_sets):
        source_label = _problem_set_source_label(item.source)
        print(f"  [{index}] {item.name.replace(chr(10), ' ')[:44]}  <{source_label}>")
    print(f"{'=' * 56}")


def _print_problem_rows(problems: list[ProblemRow]) -> None:
    print(f"\n{'=' * 56}")
    for index, problem in enumerate(problems):
        print(f"  [{index}] {problem.label}  {problem.title}")
    print(f"{'=' * 56}")


def _choose_problem_type(client, problem_types: list[ProblemTypeOption]) -> None:
    valid_types = [
        item for item in problem_types
        if any(keyword in item.name for keyword in PROBLEM_TYPE_KEYWORDS)
    ]

    if valid_types:
        if len(valid_types) == 1:
            print(f"  题型：{valid_types[0].name}")
            client.goto_problem_type(valid_types[0].url)
            return

        print("\n题型列表：")
        for index, item in enumerate(valid_types):
            print(f"  [{index}] {item.name}")
        selected_index = _prompt_index(len(valid_types), "题型")
        if selected_index is not None:
            client.goto_problem_type(valid_types[selected_index].url)
        return

    if problem_types:
        print(f"  进入题型：{problem_types[0].name}")
        client.goto_problem_type(problem_types[0].url)


def _exit_missing_dependency(module_name: str) -> None:
    print(f"[!] 缺少 Python 依赖：{module_name}")
    print("[*] 请使用 `run.bat` 启动，Windows 引导脚本会帮助安装 Python、依赖和 Playwright。")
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


def _load_generate_code():
    try:
        from ai_client import generate_code
    except ModuleNotFoundError as exc:
        _exit_missing_dependency(exc.name or "ai_client")
    return generate_code


def do_setup() -> None:
    cfg = _load_config()
    PTAClient = _load_pta_client_class()
    cfg.purge_legacy_pta_credentials()

    print("\n" + "=" * 56)
    print("  PTA 自动助手 - 安全设置")
    print("=" * 56)
    print(f"  本地数据目录：{cfg.describe_storage()}")
    print("  凭据使用 Windows DPAPI 加密保存。")
    print("  PTA 不再保存账号密码，只保存加密会话。")
    if cfg.secrets_status() == "unreadable":
        print("  当前机器无法解密已有加密数据，完成设置后会自动覆盖。")

    print("\n[1/2] AI 配置")
    print(f"  接口地址：{cfg.AI_BASE_URL}")
    print(f"  模型：    {cfg.AI_MODEL}")

    current_key = cfg.AI_API_KEY
    if current_key:
        print(f"  当前 API Key：***{current_key[-4:]}")
        keep = input("  保留当前 API Key？(Y/n)：").strip().lower()
        if keep not in {"n", "no"}:
            print("  已保留当前 API Key。")
        else:
            new_key = input("  新的 API Key：").strip()
            cfg.save_env("OPENAI_API_KEY", new_key)
    else:
        new_key = input("  API Key：").strip()
        if new_key:
            cfg.save_env("OPENAI_API_KEY", new_key)

    base_url = input(f"  接口地址 [{cfg.AI_BASE_URL}]：").strip()
    if base_url:
        cfg.save_env("OPENAI_BASE_URL", base_url)

    model = input(f"  模型 [{cfg.AI_MODEL}]：").strip()
    if model:
        cfg.save_env("OPENAI_MODEL", model)

    print("\n[2/2] PTA 会话")
    print("  首次运行或会话失效时，会弹出隔离浏览器让你手动登录。")
    print("  登录成功后只会在 `.local/pta_session.json` 中保存加密会话。")
    if cfg.session_status() == "readable":
        refresh = input("  当前已存在本地 PTA 会话，是否现在刷新？(y/N)：").strip().lower()
        should_login_now = refresh in {"y", "yes"}
    else:
        refresh = input("  是否现在打开浏览器登录 PTA 并保存会话？(Y/n)：").strip().lower()
        should_login_now = refresh not in {"n", "no"}

    importlib.reload(cfg)
    if not cfg.is_configured():
        print("\n[!] 设置未完成。必须提供 API Key。")
        return

    if not should_login_now:
        print("\n[*] AI 配置已保存。PTA 会话会在首次运行时自动获取。")
        return

    print("\n[*] 正在打开隔离浏览器以获取 PTA 会话...")
    try:
        with PTAClient() as client:
            ok = client.ensure_authenticated_session(force_manual_login=True)
            if ok:
                print("\n[OK] PTA 会话保存成功，设置完成。")
            else:
                print("\n[FAIL] PTA 会话获取未完成。你可以稍后直接运行主流程重新登录。")
    except Exception as exc:
        print(f"\n[FAIL] 会话设置出错：{exc}")


def do_config() -> None:
    cfg = _load_config()
    cfg.purge_legacy_pta_credentials()
    secret_status = cfg.secrets_status()
    session_status = cfg.session_status()

    print("\n当前配置：")
    print(f"  本地数据目录：{cfg.describe_storage()}")
    print(f"  AI 密钥状态：  {_secret_status_label(secret_status)}")
    print(f"  PTA 会话状态： {_secret_status_label(session_status)}")
    print(f"  AI 接口地址： {cfg.AI_BASE_URL}")
    print(f"  AI 模型：     {cfg.AI_MODEL}")
    print(f"  AI API Key：  {'***' + cfg.AI_API_KEY[-4:] if len(cfg.AI_API_KEY) > 4 else '未设置'}")
    print(f"  无头模式：    {cfg.BROWSER_HEADLESS}")
    print(f"  浏览器偏好：  {_browser_pref_label(cfg.BROWSER_CHANNEL)}")
    if secret_status == "unreadable":
        print("  提示：        当前 Windows 账户/设备无法解密 AI 密钥，请重新运行 setup。")
    if session_status == "unreadable":
        print("  提示：        当前 Windows 账户/设备无法解密 PTA 会话，请重新登录。")
    print("\n  运行 `python main.py setup` 可更新 AI 配置并刷新 PTA 会话。")


def do_run() -> None:
    cfg = _load_config()
    PTAClient = _load_pta_client_class()
    generate_code = _load_generate_code()
    cfg.purge_legacy_pta_credentials()

    if not cfg.is_configured():
        if cfg.secrets_status() == "unreadable":
            print("[!] 当前 Windows 账户/设备无法解密已有 AI 密钥。")
        print("[!] 当前配置不完整，正在进入设置流程...")
        do_setup()
        importlib.reload(cfg)
        if not cfg.is_configured():
            return
        print()

    try:
        print("[*] 正在启动隔离的 Playwright 浏览器...", end=" ")
        with PTAClient() as client:
            print("完成")

            print("[*] 正在检查 PTA 本地会话...")
            if not client.ensure_authenticated_session():
                print("[!] 未获得可用 PTA 会话。请重新运行并在浏览器中完成手动登录。")
                return

            print("\n[*] 正在获取题集列表...")
            problem_sets = client.list_problem_sets()
            if not problem_sets:
                print("[!] 未找到题集。")
                return

            _print_problem_sets(problem_sets)
            selected_index = _prompt_index(len(problem_sets), "题集")
            if selected_index is None:
                return

            selected_set = problem_sets[selected_index]
            print(f"[*] 已选择：{selected_set.name[:50]}")

            client.enter_problem_set(selected_set.id)
            problem_types = client.list_problem_types()
            _choose_problem_type(client, problem_types)

            print("\n[*] 正在获取题目列表...")
            problems = client.list_problems_in_table()
            if not problems:
                print("[!] 未找到题目。")
                return

            _print_problem_rows(problems)
            selected_index = _prompt_index(len(problems), "题目")
            if selected_index is None:
                return

            selected_problem = problems[selected_index]
            print(f"\n[*] 正在打开：{selected_problem.label} {selected_problem.title}")
            client.click_problem_row(selected_problem.row_index)

            problem = client.get_problem_content()
            title = problem.title or selected_problem.title
            content = problem.content

            print(f"\n{'=' * 56}")
            print(f"  {title}")
            print(f"{'=' * 56}")
            if len(content) > 1200:
                print(content[:1200])
                print("  ...(仅显示前 1200 字)")
            else:
                print(content)
            print(f"{'=' * 56}")

            print("\n[*] 正在生成代码...")
            code = generate_code(title, content)

            print(f"\n{'#' * 40}")
            print(code)
            print(f"{'#' * 40}")

            fill = input("\n要将代码填入 PTA 吗？(y/N)：").strip().lower()
            if fill not in {"y", "yes"}:
                return

            if not client.find_code_editor_and_fill(code):
                print("[!] 未定位到编辑器。生成的代码已打印在上方，你可以手动粘贴。")
                return

            submit = input("要点击提交吗？(y/N)：").strip().lower()
            if submit not in {"y", "yes"}:
                return

            if client.find_and_click_submit():
                result = client.get_submit_result()
                if result:
                    print(f"\n[*] {result}")
                else:
                    print("\n[*] 已提交，请在 PTA 页面查看最终结果。")
            else:
                print("[!] 未找到可用的提交按钮。")

    except KeyboardInterrupt:
        print("\n[*] 用户中断。")
    except Exception as exc:
        print(f"[!] 发生错误：{exc}")
        import traceback
        traceback.print_exc()
    finally:
        print("[*] 本次会话结束。\n")


def do_doctor() -> None:
    print("\n环境检查：")
    print(f"  操作系统：    {os.name} / {sys.platform}")
    print(f"  Python：      {sys.version.split()[0]}")
    print(f"  工作目录：    {os.getcwd()}")

    required_modules = ["dotenv", "openai", "playwright"]
    missing_modules = []
    for name in required_modules:
        try:
            importlib.import_module(name)
        except Exception:
            missing_modules.append(name)
    print(f"  依赖状态：    {'缺失 -> ' + ', '.join(missing_modules) if missing_modules else '正常'}")

    if sys.platform != "win32":
        print("  安全存储：    当前系统不支持")
        print("\n[!] 本工具目前仅支持 Windows。")
        return

    try:
        cfg = _load_config()
    except SystemExit:
        return
    cfg.purge_legacy_pta_credentials()

    secret_status = cfg.secrets_status()
    session_status = cfg.session_status()
    print(f"  本地数据目录：{cfg.describe_storage()}")
    print(f"  AI 密钥状态： {_secret_status_label(secret_status)}")
    print(f"  PTA 会话状态：{_secret_status_label(session_status)}")
    print(f"  设置状态：    {'已完成' if cfg.is_configured() else '缺少 AI 配置，下次运行会自动进入 setup'}")
    print(f"  无头模式：    {cfg.BROWSER_HEADLESS}")
    print(f"  浏览器偏好：  {_browser_pref_label(cfg.BROWSER_CHANNEL)}")
    if cfg.AI_BASE_URL.endswith('/v1') or cfg.AI_MODEL == "deepseek-chat":
        print("  DeepSeek 配置：检测到旧默认值，建议运行 `python main.py setup` 更新到当前默认配置")

    if importlib.util.find_spec("playwright") is not None:
        try:
            from playwright.sync_api import sync_playwright

            playwright = sync_playwright().start()
            browser_mode = "unavailable"
            browser = None

            try:
                browser = playwright.chromium.launch(headless=True)
                browser_mode = "chromium"
            except Exception:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
                browser_mode = "msedge"

            browser.close()
            playwright.stop()
            print(f"  浏览器状态：  {_browser_mode_label(browser_mode)}")
        except Exception as exc:
            print(f"  浏览器状态：  不可用（{exc}）")
    else:
        print("  浏览器状态：  未检查（Playwright 未安装）")


def do_inspect_active() -> None:
    cfg = _load_config()
    PTAClient = _load_pta_client_class()
    cfg.purge_legacy_pta_credentials()

    try:
        print("[*] 正在启动浏览器并登录 PTA...")
        with PTAClient() as client:
            if not client.ensure_authenticated_session():
                print("[!] 未获得可用 PTA 会话，无法抓取 active 页面。")
                return

            print("[*] 正在抓取 `/problem-sets/active` 页面结构...")
            summary = client.inspect_problem_set_page("/problem-sets/active")
            print("[*] 抓取完成。")
            print(f"  页面标题：{summary.title}")
            print(f"  最终地址：{summary.final_url}")
            print(f"  候选题集数：{len(summary.problem_set_candidates)}")
            print(f"  HTML：{summary.html_path}")
            print(f"  文本：{summary.text_path}")
            print(f"  截图：{summary.screenshot_path}")
            print(f"  JSON：{summary.json_path}")
    except Exception as exc:
        print(f"[!] 抓取 active 页面失败：{exc}")
        import traceback
        traceback.print_exc()


def do_reset() -> None:
    cfg = _load_config()
    data_dir = cfg.describe_storage()

    print(f"[!] 该操作会删除以下目录中的本地加密凭据和设置：{data_dir}")
    confirm = input("输入 `reset` 继续：").strip().lower()
    if confirm != "reset":
        print("[*] 已取消重置。")
        return

    if os.path.isdir(data_dir):
        shutil.rmtree(data_dir)
        print("[*] 本地数据已删除。")
    else:
        print("[*] 未发现本地数据目录。")


def main() -> None:
    commands = {"setup", "run", "config", "doctor", "inspect-active", "reset"}
    command = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in commands else None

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
