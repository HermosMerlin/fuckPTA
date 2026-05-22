FuckPTA 绿色版
==============

1. 将压缩包解压到一个普通且可写的目录。
   例如：`D:\Apps\FuckPTA\`

2. 运行 `FuckPTA.exe`。
   首次启动时，程序会在可执行文件旁边创建 `.local\`，如果缺少凭据会在界面中提示你设置。

3. 用户数据和加密凭据都保存在软件目录内：
   `.local\settings.json`
   `.local\secrets.json`

首次使用
--------
- 在右侧打开 API 设置，填写 DeepSeek API Key。
- 在右侧打开 PTA 登录。浏览器打开后完成登录，不要手动关闭浏览器，先回到程序确认登录状态。

说明
----
- 绿色版优先使用打包进去的 Playwright Chromium。
- 如果目标机器上的 Chromium 运行时异常，程序才会回退到系统 Microsoft Edge。
- 程序不会读写你的个人浏览器资料目录。
- 如果首次启动被 Windows SmartScreen 提示拦截，请在确认下载来源可信后选择“更多信息” -> “仍要运行”。
