# FuckPTA

面向 Windows 的 PTA 辅助工具。当前版本默认使用 `Textual` 构建全屏 TUI，不再依赖 `print()+input()` 的字符拼接式界面。

## 当前方向

- 主交互是常驻式 TUI
- 单题仍然是最小执行单位
- 支持在题集层直接创建整套队列
- 支持结构化任务、尝试历史、提交结果分类、失败后自动重试
- PTA 只保存加密 session，不保存账号密码
- `.local/` 持久化设置、任务、尝试、缓存和日志

## 核心模块

- `main.py`
  主入口。保留 `setup / doctor / config / inspect-active / reset` 兼容命令，默认进入 TUI。
- `tui.py`
  `Textual` 界面层，负责布局、焦点、快捷键和详情面板。
- `workflow.py`
  任务状态机、队列推进、自动重试、失败重跑、版本 diff。
- `ai_client.py`
  OpenAI 兼容 AI 适配器，支持基于判题结果的修正重试。
- `pta_client.py`
  Playwright PTA 浏览器适配器。
- `local_store.py`
  `.local/` 数据持久化。
- `app_models.py`
  稳定任务模型：`TaskRun / TaskItem / AttemptRecord / SubmissionResult / UserPreferences / ProblemSetSummary / ProblemSummary`
- `config.py`
  项目内配置和路径管理。

## 开发运行

推荐流程：

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
python main.py setup
python main.py
```

如果不想使用虚拟环境，也可以直接：

```powershell
pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

Windows 下也可以继续使用：

```powershell
run.bat
```

## 兼容命令

- `python main.py`
  启动 `Textual` TUI
- `python main.py setup`
  设置 AI 配置并可选刷新 PTA session
- `python main.py config`
  查看当前有效配置
- `python main.py doctor`
  检查依赖、配置状态和浏览器运行时
- `python main.py inspect-active`
  抓取 `/problem-sets/active` 诊断信息
- `python main.py reset`
  删除 `.local/`

## TUI 操作

当前界面分为三栏：

- 左侧：导航
- 中间：列表区
- 右侧：详情区

主要快捷键：

- `Tab / Shift+Tab`
  在不同区域切换焦点
- `↑ / ↓`
  移动当前列表焦点
- `Enter`
  打开题集、创建单题任务，或进入尝试列表
- `/`
  聚焦搜索框
- `R`
  刷新题集，或继续当前队列
- `A`
  在题集层直接整套执行；在题目层用勾选项或整题集创建队列
- `Space`
  在题目列表里勾选/取消勾选
- `S`
  提交当前生成结果
- `X`
  跳过当前题
- `F`
  仅重跑失败题
- `L`
  浏览器里完成 PTA 登录后，回到 TUI 确认登录完成
- `C`
  查看代码
- `P`
  查看 Prompt
- `J`
  查看判题结果
- `D`
  查看最近两个版本的 diff
- `U`
  恢复最近一个任务
- `Q`
  退出

## 本地数据

默认写入项目目录下的 `.local/`：

- `.local/settings.json`
- `.local/secrets.json`
- `.local/pta_session.json`
- `.local/tasks/*.json`
- `.local/attempts/<task-id>/*.json`
- `.local/cache/problem_sets.json`
- `.local/logs/app.log`

## 自动发布绿色版

仓库已配置 GitHub Actions 自动构建 Windows 绿色版：

- 推送到 `main`
  自动构建并更新 `main-latest` 预发布版本
- 推送 `v*` tag
  自动发布正式版本

相关文件：

- `.github/workflows/build-portable.yml`
- `packaging/FuckPTA.spec`
- `packaging/build_portable.ps1`

你不需要本地手工打包；GitHub Actions 会在远程安装依赖、构建并上传绿色版 zip。

## 最低验证

```powershell
python -m py_compile main.py config.py ai_client.py pta_client.py secure_storage.py app_models.py local_store.py workflow.py tui.py pta_models.py pta_diagnostics.py
```

建议再手动验证：

- `setup` 能保存 AI 配置并触发 PTA 登录
- `R` 能刷新题集
- 在题集层按 `A` 能直接创建整套队列
- 单题失败后能基于判题结果自动生成下一版
- `U` 能恢复未完成任务

## 安全说明

- 不要提交真实 API key 或 PTA session
- PTA 密码不会写入本地文件
- 机密仍然使用 Windows DPAPI 加密保存
