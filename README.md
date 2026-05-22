# FuckPTA

FuckPTA 是一个 Windows 上的 PTA 题集辅助工具。它会打开 PTA 浏览器会话，读取你选中的题集，用 DeepSeek API 生成 C/C++ 代码，并在执行界面里按队列处理题目。

这个项目面向刚学编程的计算机专业新生：你不需要理解项目内部结构，只需要准备好 PTA 登录状态和 DeepSeek API Key，然后按界面提示操作。

## 快速开始

你有两种使用方式，任选一种即可。

### 方式一：下载绿色版 exe

适合不想配置 Python 的同学。

1. 打开 GitHub Releases，下载 `FuckPTA-windows-portable-*.zip`。
2. 解压到一个普通可写目录，例如 `D:\Apps\FuckPTA\`。
3. 双击运行 `FuckPTA.exe`。
4. 进入界面后，在右侧打开 API 设置，粘贴 DeepSeek API Key。
5. 在右侧打开 PTA 登录。浏览器弹出后完成登录，不要手动关闭浏览器，先回到程序里确认登录状态。

绿色版会把设置、加密凭据和运行日志保存在程序旁边的 `.local\` 目录中。

### 方式二：自己 clone 并使用虚拟环境

适合想看代码或自己改项目的同学。

先在 GitHub 仓库页面点击 `Code`，复制 HTTPS 地址，再把下面命令里的 `<仓库地址>` 换成刚复制的地址。

```powershell
git clone <仓库地址>
cd FuckPTA
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

如果你只是想自动创建环境，也可以在项目目录里运行：

```powershell
run.bat
```

`run.bat` 会检查 Python、依赖和 Playwright 浏览器运行时，缺什么就按提示安装。

## 基本操作

- `↑ / ↓`：移动选择
- `Enter`：在首页选中或取消题集；在右侧打开 API/PTA 设置
- `→ / ←`：进入或离开右侧控制区
- `R`：刷新题集
- `Space`：首页开始执行选中的题集；执行界面开始/继续队列或提交当前版本
- `X`：首页清空选择；执行界面请求暂停
- `Esc`：关闭弹窗或返回首页
- `Q`：退出

## 自动打包

仓库已经配置 GitHub Actions：

- 推送到 `main` 会构建 Windows 绿色版，并更新 `main-latest` 预发布版本。
- 推送 `v*` tag 会构建并发布正式版本。

相关文件：`.github/workflows/build-portable.yml`、`packaging/FuckPTA.spec`、`packaging/build_portable.ps1`。

## 本地数据与安全

- API Key 和 PTA session 保存在 `.local\`，不会提交到仓库。
- PTA 密码不会写入本地文件。
- Windows 下使用 DPAPI 加密本地密钥和 PTA session。
- 不要把自己的 `.local\`、截图、日志、真实 API Key 或 PTA session 发给别人。

## 开发验证

```powershell
python -m pytest
python -m compileall -q main.py app domain infra tui usecases tests ai_client.py app_models.py config.py local_store.py pta_client.py pta_diagnostics.py pta_models.py pta_parsing.py secure_storage.py workflow.py
```
