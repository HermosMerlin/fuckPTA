# FuckPTA

一个面向 Windows 的 PTA 辅助工具：首次通过隔离浏览器手动登录 PTA，之后复用本地加密会话；读取所选题目，调用已配置的大模型生成 C 语言答案，并可在你确认后自动填回 PTA 页面，最后再选择是否提交。

## 功能概览

- 优先复用本地加密 PTA 会话；会话失效时自动弹出隔离浏览器让你手动登录
- 优先使用 Playwright 自带 Chromium；如果当前环境缺少 Chromium，再回退到系统 Microsoft Edge
- 将 AI Key 和 PTA 会话加密保存到项目目录或绿色版目录下的 `.local/`
- 缺少 AI 配置时自动进入交互式设置流程

## 快速开始

1. 下载源码，或下载绿色版压缩包。
2. 在 Windows 上运行 `run.bat`。
3. 如果本机缺少 Python 或依赖，启动脚本会自动引导安装。
4. 首次启动时按提示填写 DeepSeek 兼容 API Key。
5. 首次运行主流程时，会弹出隔离浏览器窗口让你手动登录 PTA；登录成功后自动保存本地加密会话。

## 常用命令

- `run.bat`
  Windows 下推荐入口。
- `python main.py`
  启动正常答题流程。
- `python main.py setup`
  更新 AI 配置，并可选择立即刷新 PTA 会话。
- `python main.py config`
  查看当前生效配置。
- `python main.py doctor`
  检查 Python 依赖、浏览器可用性、AI 配置和 PTA 会话状态。
- `python main.py reset`
  删除 `.local/`，下次运行时重新进入设置。

## 本地数据

- `.local/settings.json`
  非敏感本地设置。
- `.local/secrets.json`
-  使用 Windows DPAPI 加密后的 AI Key。
- `.local/pta_session.json`
  使用 Windows DPAPI 加密后的 PTA 登录会话（Cookie 与本地存储状态）。

本工具不会保存 PTA 账号密码，也不会读写你的个人浏览器资料目录。PTA 会话仅保存在项目目录下的加密文件中。

## 绿色版

发布流程会生成一个 Windows 绿色版压缩包：

- `FuckPTA-windows-portable-<version>.zip`

解压后直接运行 `FuckPTA.exe` 即可。绿色版会把 `.local/` 放在可执行文件旁边，并优先使用打包进去的 Playwright Chromium。

## 常见问题

- 如果提示加密数据无法解密，请运行 `python main.py reset` 或 `python main.py setup`。
- 如果当前环境缺少 Playwright Chromium，源码版仍可以在提示下安装；如果 Chromium 仍不可用，会回退到系统 Edge。
- 如果网络较慢或受限，Windows 启动脚本默认优先使用清华 TUNA PyPI 镜像安装依赖。
