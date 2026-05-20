"""System health snapshot use case."""

from __future__ import annotations

from domain.presentation import ApiHealth, BrowserHealth, HealthSnapshot, PtaHealth, RuntimeHealth
from infra.config_service import ConfigService
from infra.pta_service import PtaService
from infra.solver_service import SolverService


class SystemHealthUseCase:
    def __init__(
        self,
        config_service: ConfigService,
        solver_service: SolverService,
        pta_service: PtaService,
    ) -> None:
        self.config_service = config_service
        self.solver_service = solver_service
        self.pta_service = pta_service

    def get_health_snapshot(self) -> HealthSnapshot:
        runtime = self.config_service.get_runtime_config()
        solver_state, solver_detail = self.solver_service.probe()
        session_state, session_detail = self.pta_service.probe_session()
        auth_state, auth_detail = self.pta_service.probe_authenticated_session()
        browser_state, browser_detail = self.pta_service.probe_browser()

        api_state = {
            "missing": "missing",
            "ready": "ready",
            "failed": "failed",
        }.get(solver_state, "checking")
        pta_state = {
            "missing": "missing",
            "ready": "ready",
            "expired": "expired",
            "failed": "failed",
        }.get(auth_state, "logging_in")
        if browser_state == "visible_login" and pta_state != "ready":
            pta_state = "logging_in"
        runtime_state = self._runtime_state(api_state=api_state, pta_state=pta_state)

        return HealthSnapshot(
            api=ApiHealth(
                state=api_state,
                label=_api_label(api_state),
                detail=solver_detail,
                model=str(getattr(runtime, "model", "") or ""),
                base_url=str(getattr(runtime, "base_url", "") or ""),
            ),
            pta=PtaHealth(
                state=pta_state,
                label=_pta_label(pta_state),
                detail=browser_detail if pta_state == "logging_in" else (auth_detail if auth_state != "missing" else session_detail),
                resume_action="confirm_login" if pta_state == "logging_in" else "",
            ),
            browser=BrowserHealth(
                state=browser_state,
                label=_browser_label(browser_state),
                detail=browser_detail,
            ),
            runtime=RuntimeHealth(
                state=runtime_state,
                label=_runtime_label(runtime_state),
                detail=self._runtime_detail(
                    api_state=api_state,
                    pta_state=pta_state,
                    session_state=session_state,
                    solver_detail=solver_detail,
                    pta_detail=auth_detail,
                ),
            ),
        )

    @staticmethod
    def _runtime_state(*, api_state: str, pta_state: str) -> str:
        if api_state == "ready" and pta_state == "ready":
            return "ready"
        if api_state == "checking" or pta_state == "logging_in":
            return "booting"
        return "blocked"

    @staticmethod
    def _runtime_detail(
        *,
        api_state: str,
        pta_state: str,
        session_state: str,
        solver_detail: str,
        pta_detail: str,
    ) -> str:
        if api_state == "ready" and pta_state == "ready":
            return "可以加载题集并运行队列。"
        if api_state != "ready":
            return solver_detail or "API 配置尚未就绪。"
        if pta_state == "missing":
            return "未检测到 PTA 会话。"
        if pta_state == "expired":
            return pta_detail or f"PTA 会话状态为 {session_state}。"
        if pta_state == "logging_in":
            return "PTA 登录仍在进行中。"
        return pta_detail or "当前环境被阻塞。"


def _api_label(state: str) -> str:
    return {
        "missing": "未配置 API",
        "checking": "检查 API 中",
        "ready": "API 已就绪",
        "failed": "API 不可用",
    }.get(state, state)


def _pta_label(state: str) -> str:
    return {
        "missing": "未检测到 PTA 会话",
        "logging_in": "PTA 登录中",
        "ready": "PTA 已就绪",
        "expired": "PTA 会话已过期",
        "failed": "PTA 不可用",
    }.get(state, state)


def _browser_label(state: str) -> str:
    return {
        "hidden": "隐藏浏览器",
        "visible_login": "登录浏览器",
        "detached": "浏览器已断开",
        "unavailable": "浏览器不可用",
    }.get(state, state)


def _runtime_label(state: str) -> str:
    return {
        "booting": "启动中",
        "blocked": "已阻塞",
        "ready": "就绪",
    }.get(state, state)
