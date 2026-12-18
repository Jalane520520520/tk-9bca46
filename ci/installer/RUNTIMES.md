# 桌面版离线依赖（11-24，代码已补，未实装验证）

## 输入与结果

正式编译前，`installer/runtimes/` 必须有以下微软官方原版文件：
- `MicrosoftEdgeWebView2RuntimeInstallerX64.exe`：WebView2 Evergreen Standalone Installer，x64。
- `ndp48-x86-x64-allos-enu.exe`：.NET Framework 4.8 离线安装器，x86/x64。

本轮没有下载、执行这些组件，也没有构建正式安装包。下载来源、文件身份/目标架构仍须在准备真实文件时核验；仅重命名文件或仅有微软签名不能证明选对组件。不要把二进制、生成的哈希或清单当作已准备好的源码输入。

`prepare_runtimes.ps1` 由无影正式构建入口和现有 CI 正式编译步骤调用：检查文件存在和有效微软签名，记录产品版本、SHA256、预期架构、官方页面与验证时间，生成 `runtime_manifest.json` 和 `runtime_hashes.iss`。缺文件或签名失败即停止，不能拿旧哈希继续编译。该脚本不联网、不安装组件。

安装器在复制应用文件前检查 .NET Release >= 394802、WebView2 非零版本。已满足则跳过；缺失时交互确认，静默模式停止。解包后复核 SHA256、微软签名，再运行官方安装程序。只有 .NET 请求系统管理员授权；失败、取消或安装后仍未检测到组件均停止。3010/1641 显示“自行重启后重试”，不自动重启，不继续安装应用。

## 本轮验证范围

本地测试只验证编排及文本约束，不是 PowerShell 执行、Inno 编译或 Windows 安装验证。本机没有 pwsh/ISCC；共享 Windows 未被连接或修改。

发布前仍需真实验证：官方离线文件身份/架构/签名，Inno 编译，依赖齐全/缺失分支，管理员授权取消，错误退出码、需重启状态，新装及升级保留证书/账号/设置；不能删共享机组件来制造测试条件。

## 本地打包钩子核查（11-24）

本地 pywebview 6.2.1 的 distribution entry point 已注册 `pyinstaller40 / hook-dirs = webview.__pyinstaller:get_hook_dirs`。作者的 `webview/__pyinstaller/hook-webview.py` 在 Windows 调用 `collect_data_files('webview', subdir='lib')` 和 `collect_dynamic_libs('webview')`，并收集 `js`。已确认本地 lib 内有 WebView2 Core/WinForms DLL、x64/x86 Interop 及各架构 WebView2Loader。因此不另加无依据的手工 DLL 复制。

本地没有 pythonnet、PyInstaller、pwsh 或 ISCC；上述是已安装作者源码/元数据核查，不是 Windows 打包执行。pythonnet/CLR 钩子及 DLL 最终是否进入 Windows 产物仍须真实构建验证，不能因 pywebview 钩子存在就销项。

构建结果解析另有本地复现的问题：非对象 JSON 未被拒绝，字符串 `"ok": "false"` 被当作成功。现已限定 JSON 对象与布尔 `true`，并覆盖损坏结果和正常/旧发布路径。对应发布定向回归59项通过，不代表运行时安装验证。

## 第一手依据

- [Microsoft：WebView2 分发](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)
  - 原文："Include the Evergreen Standalone Installer in your app installer or updater."
  - 原文命令：`MicrosoftEdgeWebView2RuntimeInstaller{X64/X86/ARM64}.exe /silent /install`
- [Microsoft：.NET Framework 部署](https://learn.microsoft.com/en-us/dotnet/framework/deployment/deployment-guide-for-developers)
  - 原文："Prevents the setup program from rebooting automatically."
  - 原文命令：`<.NET Framework redistributable> /q /norestart /ChainingPackage <PackageName>`
  - 1641、3010 原文："A restart is required to complete the installation. This message indicates success."
- [Inno：PrepareToInstall](https://jrsoftware.org/ishelp/topic_scriptevents.htm)
  - 原文："Return a non empty string to instruct Setup to stop at the Preparing to Install wizard page"
- [Inno：Exec](https://jrsoftware.org/ishelp/topic_isxfunc_exec.htm)
- [Inno：ExtractTemporaryFile](https://jrsoftware.org/ishelp/topic_isxfunc_extracttemporaryfile.htm)
- [Inno：GetSHA256OfFile](https://jrsoftware.org/ishelp/topic_isxfunc_getsha256offile.htm)
- [Microsoft：Start-Process](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.management/start-process?view=powershell-5.1)
