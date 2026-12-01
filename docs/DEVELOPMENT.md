# 构建与验证

当前正式交付为 Windows x64 单文件 EXE，版本以 `app_meta.py` 为准。

开发批次、功能入口与每期验收范围见 [开发路线图](ROADMAP.md)。

## 开发环境

Windows 10/11 x64、CPython 3.14、.NET Framework 4.8。构建脚本使用系统的 C# 编译器。

```powershell
git clone https://github.com/AirYang-1/ClearSweep.git
Set-Location ClearSweep
py -3.14 -m venv .venv-qt
.\.venv-qt\Scripts\python.exe -m pip install -r requirements-qt.txt
.\BuildQt.ps1
```

结果为根目录 `ClearSweep.exe`；它包含 Python、Qt 和操作引擎，不依赖源码目录。系统仍需 .NET Framework 4.8。

## 验证

```powershell
.\BuildFixtures.ps1
.\.venv-qt\Scripts\python.exe -m unittest test_qt test_appearance test_startup_feedback test_compatibility test_update_and_space
.\.venv-qt\Scripts\python.exe verify_package.py
.\.venv-qt\Scripts\python.exe verify_layout.py verification-layout
.\.venv-qt\Scripts\python.exe verify_glass_ui.py verification-ui
```

`verify_core_workflow.py` 只处理自身带 GUID 标记的目录和 HKCU 登记，验证回收站与注册表备份恢复。它会创建并恢复专属测试数据，不使用真实第三方软件作为卸载目标。

构建输出、测试截图、日志、本机软件清单和开发虚拟环境不提交。`.gitignore` 使用源码白名单。新增需要发布的源码或文档时同步更新发布清单。

## 发布

源码、[使用说明](USER_GUIDE.md)、[更新日志](../CHANGELOG.md) 和 [单文件下载](https://github.com/AirYang-1/ClearSweep/releases) 统一由公开仓库提供。主分支采用 [GPL v3](../LICENSE)。已发布的 v2.1.2 源码和当时适用的 MIT 许可证见 [`v2.1.2-source`](https://github.com/AirYang-1/ClearSweep/tree/v2.1.2-source)。

1. 更新 `app_meta.py`、更新日志和第三方声明。从准备发布的源码构建 `ClearSweep.exe` 并运行 `verify_package.py`。
2. 运行 `python tools/prepare_publication.py` 生成校验文件及第三方声明。审阅并提交计划中的文件，再将 `main` 推送到公开仓库。
3. 使用已授权的 GitHub CLI 运行 `python tools/publish_github.py`。脚本检查当前提交、公开仓库和版本标签，发布 `ClearSweep.exe`、`SHA256SUMS.txt`、`ThirdPartyNotices.txt` 和 `LICENSE`，并在发布说明链接到该版本的源码归档。发布后匿名校验 EXE 的 SHA-256。
