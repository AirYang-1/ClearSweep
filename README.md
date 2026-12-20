# ClearSweep

Windows 软件管理与卸载工具 · 深色玻璃界面 · 单文件免安装

## 下载

**[下载最新版 ClearSweep.exe](https://github.com/AirYang-1/ClearSweep/releases/latest/download/ClearSweep.exe)**

[全部版本与更新说明](https://github.com/AirYang-1/ClearSweep/releases) · [SHA-256 校验](https://github.com/AirYang-1/ClearSweep/releases/latest/download/SHA256SUMS.txt)

**[完整使用说明](docs/USER_GUIDE.md)** · **[更新日志](CHANGELOG.md)** · **[开发路线图](docs/ROADMAP.md)** · [从源码构建](docs/DEVELOPMENT.md)

[功能对照表](docs/FEATURE_MATRIX.md) 可查每项功能的实际入口、适用版本和规划范围。[质量记录](docs/QUALITY.md) 列出已知限制、修复进度及验证结果。

v2.2.0 增加串行卸载队列、批量残留审阅、商店应用卸载、MSI 诊断和占用重试。各版 EXE 和校验文件见 [Releases](https://github.com/AirYang-1/ClearSweep/releases)，源码入口见 [源码与反馈](#源码与反馈)。

### 主分支预览（尚未随 v2.2.0 发布）

主分支已加入软件分组、收藏、[配置迁移](docs/USER_GUIDE.md#迁移软件视图与扫描规则)、[分主题壁纸](docs/USER_GUIDE.md#分主题壁纸)和[英文及日文界面预览](docs/USER_GUIDE.md#切换界面语言)。启动卡片、卸载队列、残留审阅、系统工具、[卸载救援与 MSI 诊断](docs/USER_GUIDE.md#卸载救援)以及[文件占用与重试](docs/USER_GUIDE.md#文件占用与卸载重试)会跟随界面语言。

[卸载确认](docs/USER_GUIDE.md#3-卸载软件)显示发布者、版本、登记来源和命令。若确认期间软件更新或登记失效，ClearSweep 会停止启动原卸载器，提示刷新后重新选择。窄窗口优先显示软件名和行内操作。

[操作历史与恢复中心](docs/USER_GUIDE.md#操作历史与恢复中心)支持用简中、繁中、英文或日文搜索操作和结果。HTML 报告跟随界面语言，默认隐藏路径和诊断详情。

[磁盘快照历史](docs/USER_GUIDE.md#磁盘快照历史)支持同一目录多次保存和对比。页面显示历史大小、本次大小和增减量。变化超过 100 项时，同时显示变化总数和按变化幅度排列的前 100 项。

[关键词查找](docs/USER_GUIDE.md#关键词查找历史残留与失效登记)、卸载救援和文件占用支持按当前输入刷新。救援页在窄窗口中将常用操作固定在详情下方。这些主分支改动将在后续下载版提供，进度见[未发布更新](CHANGELOG.md#未发布)。

### 运行环境

支持 Windows 10/11 x64。版本号和文件大小以对应的 Release 为准。

下载 EXE 后双击运行，按 Windows 提示确认管理员权限。EXE 自带 Python、Qt 和运行组件。
依赖 Windows 的 .NET Framework 4.8。单文件启动会先解包运行组件，随后显示软件清单。

## 功能

- 显示软件图标、版本、发布者、估算体积及安装/维护日期，支持搜索、分类和清单导出。
- 确认后启动软件自带的卸载器；卸载成功后询问是否查看关联残留。
- 桌面应用可多选加入卸载队列。程序逐项重新核对登记、启动原卸载器并刷新软件清单，结果可按软件打开残留审阅和操作历史。
- 商店应用按当前登录账户逐项确认卸载，不加入桌面软件队列。完成后核验清单，结果可在操作历史查看。受保护应用使用 Windows 设置入口。
- MSI 诊断显示产品代码、组件状态、安装范围和缓存情况。符合条件的项目可通过 Windows Installer 修改、修复或卸载，并查看操作结果。
- 文件占用诊断显示 Windows 报告的占用进程。可请求关闭、单独确认结束或把诊断加入报告，也可从失败记录核对卸载重试条件。
- 「批量审阅残留」集中扫描队列中已成功卸载的软件。相同路径可汇总查看，各软件的依据和目录勾选单独保留。
- 残留逐项审阅、默认不勾选；文件移入回收站，孤立卸载登记单独确认并备份。
- 专项扫描根据本机历史定位卸载后留下的安装目录。失效登记提供处理入口或诊断详情，可核对完整路径并定位关联软件。
- 空间分析支持查看大文件和大目录、按范围保存基线并对比增长、复核后回收单个大文件。
- 应用缓存、临时文件和 AI 模型分别提供审阅入口，按项目显示占用和保护原因。
- 维护工具可检查失效的静态右键菜单和「此电脑」图标登记、备份驱动包，并打开 Windows 自带维护入口。
- 启动后后台检查新版。收到提示时可选择「稍后」，也可点击「下载最新版」打开对应的 GitHub Release。
- 当前用户启动项可备份禁用和恢复，系统范围启动项仅供查看。
- 提供九套预设和独立的自定义主题。圆形色盘可调整主色与光效色，光效可跟随主色或独立设置。外观还支持调节动效、光效强度、透明度、壁纸和字号，主要界面支持简繁切换，启动界面同步已保存的主题。
- 「设置」分为常规、外观、扫描规则、数据与备份、系统集成、更新与关于。可以在更新与关于校验官方 EXE。扫描结果支持用本机 Ollama 模型辅助解释。

## 使用说明

1. 双击 **ClearSweep.exe**，打开「软件管理 → 已安装」，搜索并选中要卸载的软件。
2. 点击「卸载软件」，核对软件名称与卸载命令，再按原卸载器的提示操作。
3. 卸载成功后，按提示打开「残留审阅」。核对完整路径和关联依据，再逐项勾选并确认处理。

**清理前请确认目录只属于目标软件。** 遇到共享目录、扫描中断或无法核实的文件，先跳过并重新审阅。重要文件请另留副本。详见[残留审阅](docs/USER_GUIDE.md#4-审阅与清理残留)和[恢复方式](docs/USER_GUIDE.md#操作历史与恢复中心)。

在界面顶部点击「找功能」或按 `Ctrl+K`，可按名称查找入口，例如「卸载救援」「恢复中心」或「磁盘占用」。常用操作可从 [使用手册目录](docs/USER_GUIDE.md#按任务查找) 直达。

文件可从 Windows 回收站恢复。注册表备份保存在 `%LocalAppData%\ClearSweep\Backups`；
启动项恢复数据保存在 `%LocalAppData%\ClearSweep\DisabledStartupV2`，请保留。

日期带 `*` 表示卸载登记更新时间参考，不等同于首次安装时间。
本版本不提供系统服务/计划任务清理、商店应用强制删除或无提示批量卸载。

## 校验下载

在 PowerShell 中运行：

```powershell
Get-FileHash .\ClearSweep.exe -Algorithm SHA256
```

将结果与同一 Release 的 `SHA256SUMS.txt` 对照。

## 源码与反馈

ClearSweep 的自有源码和构建脚本采用 [GNU GPL v3（GPL-3.0-only）](LICENSE)，版权归 AirYang-1 所有。你可以使用、修改和商用。分发修改版时，须按 GPL v3 授权并向接收者提供对应源码。Qt/PySide6、Python 等组件适用各自的许可证，详见 [第三方声明](THIRD_PARTY_NOTICES.md)。

源码、构建脚本和单文件 EXE 都在本仓库发布。v2.2.0 起可按 Release 标签查阅对应源码。

AirYang-1 名下的 ClearSweep 历史版本自有源码和构建脚本也按 GPL-3.0-only 授权。v2.1.2 提供 [带 GPL v3 许可证的源码归档](https://github.com/AirYang-1/ClearSweep/tree/v2.1.2-source-gpl)。此前已授予的许可继续有效。

[提交问题或功能建议](https://github.com/AirYang-1/ClearSweep/issues)
