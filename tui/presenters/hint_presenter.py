"""Hint bar presenter."""

from __future__ import annotations

from domain.enums import ModalState, OnboardingStep, ScreenMode
from tui.presenters.modal_presenter import present_modal
from tui.ui_text import is_startup_loading_screen, localize_text
from tui.view_models import read_value


def present_hint(state) -> str:
    modal = present_modal(state)
    if modal is not None and modal.hint:
        return modal.hint

    snapshot = read_value(state, "hint_snapshot", default=None) or read_value(
        getattr(state, "ui", None),
        "hint_snapshot",
        default=None,
    )
    if snapshot is not None:
        message = read_value(snapshot, "message", "hint", "body", default="")
        if message:
            return localize_text(message)

    if is_startup_loading_screen(state):
        return "启动中，暂不可操作。"

    if state.center_view == ScreenMode.ONBOARDING:
        if state.onboarding.step == OnboardingStep.API_CONFIG:
            return "回车打开 API 配置。Tab 在弹窗字段间切换。"
        if state.onboarding.step == OnboardingStep.PTA_LOGIN:
            return "回车执行当前登录操作，可选择打开浏览器或确认登录。"
        return "初始化完成后可按 Esc 返回。"

    if state.center_view == ScreenMode.SETS:
        return "回车打开高亮题集。Z 选择整套题集。P 打开偏好设置。"
    if state.center_view == ScreenMode.PROBLEMS:
        return "Z 选择当前题目。空格进入确认。R 刷新题集。Esc 返回。"
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return "空格准备队列。左右切到右栏操作。X 清空选择。Esc 返回。"
    if state.center_view == ScreenMode.QUEUE:
        return "空格开始或继续。X 暂停。回车打开尝试记录。右栏可提交当前版本。"
    if state.center_view == ScreenMode.ATTEMPTS:
        return "Esc 返回队列。左右切换查看模式。C/J/D/T 直达结果、代码、差异和提示词。"
    return ""
