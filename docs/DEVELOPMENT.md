# 构建与验证

当前正式交付为 Windows x64 单文件 EXE，正式版本与对应源代码以 [Releases](https://github.com/AirYang-1/ClearSweep/releases) 的发布标签为准。构建时读取 `app_meta.py`。

查开发顺序见[路线图](ROADMAP.md)，查入口与交付边界见[功能对照表](FEATURE_MATRIX.md)，查问题进度与复核条件见[质量记录](QUALITY.md)。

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

每个开发批次只测试新增功能、修改的行为和受影响的调用入口。根据改动范围选择对应的测试类、测试方法或界面流程。涉及共用控件或操作引擎时，覆盖实际受影响的页面或操作。

### P0 运行账户与单文件兼容性

[当前顺序](ROADMAP.md#priorities)沿用功能编号。[F072](FEATURE_MATRIX.md#f072) 与 [A06](QUALITY.md#a06) 共用一次性核对流程。Qt 工作线程在任务范围内绑定启动账户，嵌套操作继承该约束，退出时复原线程上下文。比较[桌面外壳窗口](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getshellwindow)与进程[访问令牌](https://learn.microsoft.com/en-us/windows/win32/secauthz/access-tokens)中的用户标识。显示名不参与判定。

`account-check` 只核对账户与单文件宿主，不请求提升。只有用户确认后才提交 `account-consent`，沿用单次授权管道。专用分支不接收路径、目标或命令，只返回与当前请求对应的编号。引擎回执仅含动作、请求号和状态。界面复核信号来源、当前请求与桌面账户，不把原始错误写入结果提示。测试不创建操作记录，不授予后续操作权限。

```powershell
.\VerifyInventory.ps1 -ConsentOnly
.\.venv-qt\Scripts\python.exe -m unittest test_privileges test_inventory_cli test_startup_feedback
.\.venv-qt\Scripts\python.exe verify_languages.py .\consent-check --consent
```

原生检查使用两个普通权限进程模拟授权交接，在登记测试之前返回。界面测试替换工作线程调度，不会请求真实 UAC。实机仍按 [A06](QUALITY.md#a06) 逐项验收，启动检查见[启动计时](#启动计时)。

### 卸载队列预检与单项运行

[F031](FEATURE_MATRIX.md#f031) 在 `QueueAssessment.cs` 以无图标、无安装历史写入的方式重新读取清单。检查请求只接受有登记标识的当前队列。按顺序比对软件身份和修订，再检查本机路径、链接、文件属性及可选的 `QuietUninstallString`。复用有长度上限的 UTF-16 登记读取，响应限定为软件 ID、原修订、文件状态和声明类别。静默值留在原生进程中，不传给界面、队列文件或日志。微软的 [Windows Installer 卸载登记说明](https://learn.microsoft.com/en-us/windows/win32/msi/uninstall-registry-key) 列出标准卸载入口，[安装器选项](https://learn.microsoft.com/en-us/windows/win32/msi/standard-installer-command-line-options) 对静默交互和重启另有约定，检查不据此推断可执行参数。

`uninstall_queue.py` 将会话选项与确认清单一起固定。每次一项时只确认和调度队首。本批已确认移除的登记在刷新后重新出现时停止自动跳转。只在仍处于队列、没有暂停或未决操作时打开批量审阅页。所有写入仍使用原卸载流程。预检数据不授权执行，队列变更、离页、取消和旧回复都不能沿用检查结果。

定向验证使用 `VerifyInventory.ps1 -QueueAssessmentOnly`、`-BrokenReferencesOnly`、`python -m unittest test_qt.UninstallQueueTests` 以及 `verify_languages.py --queue-options`、`--review`。原生测试只检查样本元数据，模拟回执覆盖单次调度、暂停、待重启、登记重现与离页。

### 失效程序路径、应用图标和打开方式

[F051](FEATURE_MATRIX.md#f051) 把程序引用审阅独立到 `BrokenReferences.cs`。依据微软的[应用注册](https://learn.microsoft.com/en-us/windows/win32/shell/app-registration)、[图标登记](https://learn.microsoft.com/en-us/windows/win32/shell/how-to-assign-a-custom-icon-to-a-file-type)和 [WOW64 共享键](https://learn.microsoft.com/en-us/windows/win32/winprog64/shared-registry-keys)分别枚举 HKCU 与 HKLM 原生视图。先识别 App Paths、Applications 下的 DefaultIcon 和 open 命令，再检查固定盘、路径保护、归属、同名项及扩展名引用。只解析目标文件，界面不接收命令参数。链接、格式不明和访问不完整时不推断失效。

可写项只接受两个固定叶子类型。按 [RegQueryValueExW](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regqueryvalueexw) 的长度、类型和字符串终止符核对值。修订绑定类型、路径、视图、时间、原始值和展开目标。使用 [reg export](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/reg-export) 后锁住备份核对单键及精确值，重新读清单，在排除规则锁内用[事务打开](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regopenkeytransactedw)复查并[删除单个叶子](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regdeletekeytransactedw)。历史回执分别核对账户、完整路径、视图及摘要。没有通用删除接口。

定向验证命令为 `VerifyInventory.ps1 -BrokenReferencesOnly`、`python -m unittest test_broken_references` 和 `python verify_languages.py --references`。本机只读扫描另测。测试登记仅在随机测试路径的未提交事务内暂存。

### 按症状查找系统工具并对照读数

[F116](FEATURE_MATRIX.md#f116) 将症状、检查范围、操作说明、复核方式与固定目标绑定，不接受任意程序、服务名或参数。Windows 桌面版本不足时关闭执行入口。以 [SERVICE_QUERY_STATUS](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-queryservicestatus) 和 [SERVICE_QUERY_CONFIG](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-queryserviceconfigw) 分开读取 8 个固定服务，按需服务停止不推断为错误。用 [GetDiskFreeSpaceEx](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdiskfreespaceexw) 读取账户可用容量。网络、Hosts 和 PATH 沿用现有只读逻辑，返回计数，不向持有会话读数的组件传递地址、原文和路径。

每个症状单独保留第一份完整读数和最近值，收到非当前任务、账户发生改变或结果字段不同均不比较。对照失败不覆盖完整基准。复核步骤参考 [Windows 打印服务](https://support.microsoft.com/en-us/windows/hardware/printer/fix-print-spooler-service-not-running-errors-in-windows)、[搜索索引](https://support.microsoft.com/en-gb/windows/experience/performance-optimization/search-indexing-in-windows)、[连接排查](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows) 和 [Windows 更新疑难解答](https://support.microsoft.com/en-gb/windows/experience/windows-update-troubleshooter)，交接至[固定系统入口](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings-app)或已有诊断页。

定向测试 `test_repair_guides`、相邻配置页和 `test_qt.WindowsToolsTests`。用 `verify_languages.py <输出目录> --repair` 检查症状直达、离开与返回、F5、只读基准和非完整提示。

### Windows、Office 和浏览器隐私策略

[F109](FEATURE_MATRIX.md#f109) 在现有「配置诊断」加入 15 项固定定义，合计 28 个适用来源。使用[只读打开的事务句柄](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regopenkeytransactedw)与[定长数值读取](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regqueryvalueexw)，不枚举任意键。只认 DWORD 的四字节值，例外名单仅读类型和长度。逐层拦截意外链接，账户变更和跨页旧回执不回填结果。

- Windows 使用[诊断数据](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-system#allowtelemetry)、[应用隐私](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-privacy#letappsaccesscamera)和本机 AppPrivacy.admx 核对范围与数值。[系统入口](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings-app)由代码固定。
- Office 根据[联网体验与客户端诊断登记表](https://learn.microsoft.com/en-us/microsoft-365-apps/privacy/manage-privacy-controls#control-privacy-settings-by-editing-the-registry)分别解读不同路径和取值。[帐户隐私](https://support.microsoft.com/en-us/privacy/access-your-account-privacy-settings)由 Office 提供。
- 浏览器采用 [Edge 搜索建议](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-policies/searchsuggestenabled)、[个性化](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-policies/personalizationreportingenabled)、[Chrome 登记位置](https://support.google.com/chrome/a/answer/9131254?hl=en)、[搜索建议](https://chromium.googlesource.com/chromium/src/+/main/components/policy/resources/templates/policy_definitions/Miscellaneous/SearchSuggestEnabled.yaml)、[报告](https://chromium.googlesource.com/chromium/src/+/main/components/policy/resources/templates/policy_definitions/Miscellaneous/MetricsReportingEnabled.yaml)和 [Firefox 策略模板](https://mozilla.github.io/policy-templates/)。只比较各来源，避免将建议值当成强制项。

运行 `test_privacy_policy` 和同页的 PATH、网络、Hosts 测试。界面用 `verify_languages.py <输出目录> --policy`，复核筛选、无权限、复制固定地址、外链及刷新。

### Hosts 原文、重复行和账户备份对照

[F106](FEATURE_MATRIX.md#f106) 按[Windows Hosts 文本格式](https://support.microsoft.com/en-us/windows/experience/how-to-reset-the-hosts-file-back-to-the-default)区分完整行、注释、别名和同名不同地址。仅允许已有更早相同行的简单一对一记录切换固定注释前缀。账户备份先排他新建、落盘、重新解保护核验。明文文件头只提供备份类型提示，核对时必须与受保护内容一致。原始内容不进入操作历史或报告。

提权通道只接受固定动作、桌面账户和由行号及源内容指纹组成的请求。普通引擎、确认窗口和执行端先后从系统目录复算差异。保持父目录句柄，拒绝重解析、多硬链接与异常属性。[文件句柄](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)校验身份与内容，同目录新副本落盘复读后执行 [ReplaceFile](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew)，两端再核对完整结果。文件在授权过程中发生变化、被占用或回执缺失时不自动重试。

验证用 `test_hosts_review`、`test_network_review`、权限与操作日志测试、`VerifyInventory.ps1 -HostsReviewOnly` 及 `verify_languages.py <输出目录> --hosts`。清单用 `-InventoryOnly` 检查内存图标与合并规则，依赖明确断言。Windows 已知文件夹不会随测试进程的 LOCALAPPDATA 重定向，清单读取使用 `inventory-readonly`。

### 网络接口、单域名解析和延迟

[F107](FEATURE_MATRIX.md#f107) 从 [NetworkInterface](https://learn.microsoft.com/en-us/dotnet/api/system.net.networkinformation.networkinterface.getipproperties?view=net-10.0) 采集本机接口及单播、网关、DNS、速率和 DHCP 状态。枚举与网络请求是独立操作。单域名输入经归一化后在界面确认，原生侧再次校验，绑定桌面账户、请求号、查询名与测试选项。[系统解析](https://learn.microsoft.com/en-us/dotnet/api/system.net.dns.gethostaddresses?view=netframework-4.8)等待上限 5.5 秒，完整公网结果最多触发一次 [ICMP 回显](https://learn.microsoft.com/en-us/dotnet/api/system.net.networkinformation.ping.send?view=netframework-4.8)，等待上限 1.5 秒。没有端口、目标列表、指定 DNS 或后台重试参数。

[刷新缓存](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/ipconfig)仅使用系统目录的固定命令与参数，确认并写入开始记录后执行，不自动提权。DNS 配置使用 [Windows 网络设置](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)。离页作废请求，取消未派发的查询，普通和详细报告均不保存域名或地址。

定向运行 `test_network_review`、`test_path_review`、历史、关闭、桥接及语言测试，原生运行 `.\VerifyInventory.ps1 -NetworkReviewOnly`。界面运行 `verify_languages.py <输出目录>` 的 `--network`、`--path-review`。外部解析、ICMP 和缓存刷新均用替身。

### 配置诊断与用户 PATH 重复项恢复

[F105](FEATURE_MATRIX.md#f105) 新增独立的配置诊断页。后台任务只返回当前页、当前账户的结果。读取[已保存的环境变量](https://learn.microsoft.com/en-us/windows/win32/procthread/environment-variables)时限定 PATH，按值类型展开常用本机目录，不读取任意名称的变量。重复引用以原始字符串复核，系统、不可核实和缺失条目均只读。

每次更改只允许增减一条可确认的重复引用。原值、变更后值、类型、位置、账户及操作编号通过[当前账户保护](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)保存在独立备份中。确认时复核值和修订时间，在[事务](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regopenkeytransactedw)内保留原类型及其他字符，回读成功后发送 [WM_SETTINGCHANGE](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-settingchange)。结果不明确时提示复核。

运行 `test_path_review`、`test_desktop_entries`、维护页、历史、关闭和语言测试。运行 `verify_languages.py <输出目录>` 的 `--path-review`、`--windows-tools`、`--components` 和 `--desktop-entries`。Qt 通知信号与属性在同一个元对象中声明，子类实现内容生成。

### 桌面右键入口、运行别名与终端

[F103](FEATURE_MATRIX.md#f103) 和 [F104](FEATURE_MATRIX.md#f104) 共用应用选择、账户与文件核验。桌面入口使用 [Shell 静态菜单](https://learn.microsoft.com/en-us/windows/win32/shell/fa-verbs)，运行别名只写当前用户的 [App Paths](https://learn.microsoft.com/en-us/windows/win32/shell/app-registration)，保留 cs- 前缀，分别检查本机搜索目录、32 位和 64 位登记。[终端](https://learn.microsoft.com/en-us/windows/terminal/faq)仅通过固定的[应用标识](https://learn.microsoft.com/en-us/windows/configuration/store/find-aumid)打开，不传入命令。

[注册表事务](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regcreatekeytransactedw)中逐级检查路径，识别当前账户的 Classes 链接和系统共享的 App Paths。确认时重读原始登记，创建后回读账户保护标记、名称、目标与子项，撤回时比较同一登记和时间戳。只移除匹配的值与空键，提交后[通知外壳](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shchangenotify)。无法确认回读时提示重新核对。

定向运行 `test_desktop_entries`、`test_entry_review`、历史、关闭和语言目录测试。原生登记验证限定在临时专用前缀，拦截提交和外壳通知，最终回滚。运行 `verify_languages.py <输出目录>` 的 `--desktop-entries`、`--entries` 和 `--shell`。

### 登录启动快捷方式与备注

[F102](FEATURE_MATRIX.md#f102) 从[系统定义的目录](https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid)定位固定应用，复用签名验证并固定路径和文件身份。仅在当前桌面账户、普通权限下操作，重新读取已有启动项、备份和 Windows 状态，预览与提交必须一致。创建时先在数据目录临时生成无参数的 [Shell 链接](https://learn.microsoft.com/en-us/windows/win32/shell/links)，文件数据流中的[当前账户保护记录](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)包含程序编号、路径和链接摘要。编辑仅允许改备注。提交与安装包下载共用[按句柄改名](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-setfileinformationbyhandle)，不替换已有文件。

定向运行 `test_entry_review`、启动项批次与账户核对、目录锁、安装包、关闭及语言测试。运行 `verify_languages.py <输出目录>` 的 `--entries`、`--startup-state`、`--batches`。仅在临时目录使用不可执行样本验证真实链接，真实启动目录只读。

### 官方安装包核验与逐项装机

[F097](FEATURE_MATRIX.md#f097) 和 [F098](FEATURE_MATRIX.md#f098) 仅从固定厂商仓库读取 [正式发布](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) 与 [资产摘要](https://docs.github.com/en/rest/releases/assets#get-a-release-asset)。本批范围取 [Git for Windows](https://gitforwindows.org/requirements.html)、[PowerToys](https://learn.microsoft.com/en-us/windows/powertoys/install) 和 Notepad++ 的 x64 交集，额外限制为 Windows 10 版本 2004 起。核对版本与文件名、仓库、下载 URL、唯一文件、大小和摘要。只允许一次与仓库编号匹配的 GitHub 发布资源跳转，安装包上限 512 MiB，预览有效期 15 分钟。新增来源时需实测命名、签名者及重定向，不能从清单取得可执行参数。

临时文件保留 [Windows 下载区域](https://learn.microsoft.com/en-us/previous-versions/windows/internet-explorer/ie-developer/platform-apis/ms537029(v=vs.85))，交给原生引擎执行同句柄 SHA-256 和 [WinVerifyTrust](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust) 检查。临时后缀仅供校验。持有本地目录句柄，独占复核文件身份和哈希后[按句柄提交](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-setfileinformationbyhandle)，不替换已有文件。打开时再查当前账户、普通权限、目录、标记、内容及签名证书。交给 Windows 时不添加参数。取消不会触发后一项。

定向运行 `test_package_review`、`test_source_review`、关闭、历史、更新核验及语言目录测试。运行 `.\VerifyInventory.ps1 -SignatureOnly` 和 `verify_languages.py <输出目录>` 的 `--packages`、`--sources`、`--closing`。自动化测试的网络及安装器调用均使用替身。

### 软件来源、装机清单与本机打开方式

[F097](FEATURE_MATRIX.md#f097) 与 [F098](FEATURE_MATRIX.md#f098)、[F099](FEATURE_MATRIX.md#f099) 共用 [固定来源目录](../source_catalog.py)，核对官网地址与支持格式，例如 [7-Zip](https://www.7-zip.org/download.html) 和 [SumatraPDF](https://www.sumatrapdfreader.org/download-free-pdf-viewer)。每项使用稳定 ID。导出以新建方式写本地 JSON，导入先检查结构、账户、最终目录和文件身份，确认时复读清单并核对预览时的原始字节与当前清单。

通过 [AssocQueryStringW](https://learn.microsoft.com/en-us/windows/win32/api/shlwapi/nf-shlwapi-assocquerystringw) 查询 [ProgID、可执行文件名及应用名](https://learn.microsoft.com/en-us/windows/win32/api/shlwapi/ne-shlwapi-assocstr)，只读取 [OpenWithProgids](https://learn.microsoft.com/en-us/windows/win32/shell/how-to-include-an-application-on-the-open-with-dialog-box) 的登记名。每个来源最多 64 个，截断或失败显示提示。页面与任务标识、扩展名或桌面账户变化时丢弃失效结果。不会读取 OpenWithList 使用历史，也不把选中文件交给处理程序。

运行 `python -m unittest test_source_review`，并复测共享文件选择器、语言目录、软件视图和导出。用 `verify_languages.py <输出目录> --sources` 覆盖软件管理页签、空结果、清单顺序与关联推荐。

### 便携偏好、上一份恢复与本机回退

[F071](FEATURE_MATRIX.md#f071) 只为明确连接的 [本机或移动盘目录](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getdrivetypew) 加载界面与固定工具 ID。窗口位置和壁纸仍按原路径读写。位置绑定使用 [Windows 当前账户数据保护](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)，可携带的偏好文件本身是明文。启动画面只读取本机配色。连接前检查本机备份目录存在性，不读取备份内容。

共用 [目录句柄](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) 验证最终路径和重解析点。写入前复核账户、目录身份、原内容和本机绑定，排他写入期间把当前与上一份组合为一份 [QSaveFile](https://doc.qt.io/qt-6/qsavefile.html) 提交。主机配置和便携文件属于不同卷，无法组成跨设备事务，首次绑定写入失败时可重新选择已建立的便携目录。

运行 `python -m unittest test_portable_profile test_qt.WindowsToolsTests test_driver_review.BackupFiles`，定向复测外观保存、启动探针和配置导入。分别执行 `.\VerifyInventory.ps1 -ReviewSnapshotOnly` 和 `-ResidualProtectionOnly`。界面用 `verify_languages.py <输出目录> --portable`、`--windows-tools` 和 `verify_configuration_ui.py <输出目录>`。

### 应用权限声明、通知与后台活动

[F046](FEATURE_MATRIX.md#f046) 复用商店应用签名、状态与入口检查，读取当前账户普通应用的 [Appx 清单](https://learn.microsoft.com/en-us/powershell/module/appx/get-appxpackagemanifest?view=windowsserver2025-ps)。只收集白名单内的 [Capabilities](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/app-capability-declarations) 和 [后台扩展声明](https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/uapmanifestschema/element-backgroundtasks)。按包全名绑定跳转，同系列冲突不提供直达。读取通知和[发送通知](https://support.microsoft.com/en-us/windows/experience/notifications-and-do-not-disturb-in-windows)分开处理，跳转只使用固定 [Windows 设置 URI](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings) 与已核验的系列名称。页面不推断实时权限，不记入操作历史。

运行 `python -m unittest test_app_permissions test_component_review test_system_options.OptionsFlow test_qt.StoreUninstallTests` 和 `python verify_languages.py <输出目录> --permissions`。共享页面用 `--components`、`--system-options`，商店操作用 `python verify_store_ui.py <输出目录>`。合成清单覆盖空声明、隐藏入口、读取失败和旧版本。真实账户检查仅汇总数量。

### 驱动版本证据、独立备份与逐文件核对

[F081](FEATURE_MATRIX.md#f081) [PnPUtil](https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/pnputil-command-syntax) 的清单与 [Win32_PnPSignedDriver](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/whqlprov/win32-pnpsigneddriver) 的关联数分开读取，只返回汇总，不传回设备标识。通过 [SetupGetInfDriverStoreLocation](https://learn.microsoft.com/en-us/windows/win32/api/setupapi/nf-setupapi-setupgetinfdriverstorelocationw) 核对系统仓库的 INF。仅比较可解析的 [Manufacturer](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-manufacturer-section) 与 [Models](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-models-section) 声明及 [DriverVer](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-driverver-directive)，不推断 Windows 的实际设备优先级。

备份或比对绑定当前账户、代次、OEM 编号、原始名称、INF 摘要和目标目录身份。执行前后重查原包和排除规则，目录句柄阻止替换，备份中的硬链接、重解析点、占位项和含混路径会中断核对。只比对原包中已有的文件，额外子树按一个额外项目计。执行一次固定的导出命令并检查返回目录。SHA-256 一致不等于驱动签名、硬件兼容和恢复验收。

运行 `python -m unittest test_driver_review test_update_and_space.MaintenanceTests.test_driver_reader_keeps_only_store_packages_and_reports_device_association test_qt.WindowCloseTests.test_close_policy_is_based_on_dispatched_action_not_busy_or_confirmation test_qt.ScanLifecycleTests.test_late_stop_covers_cache_search_shell_and_driver_actions`。界面脚本 `python verify_languages.py <输出目录> --drivers` 用合成数据，复用工具页面另跑 `--tools`。测试不需要安装、移除或导出实际驱动。

### 休眠文件、快速启动与 Windows 选项

[F080](FEATURE_MATRIX.md#f080) 与 [F110](FEATURE_MATRIX.md#f110) 共用只读卡片和系统检查的请求、账户校验。以系统目录推导磁盘根，读取账户可用空间和三个指定文件的元数据。优先复用 StorageMetadata 的文件句柄检查。遇到共享或权限限制时，只接受非链接、非离线的指定文件目录项长度，不补算分配量。

[电源能力](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-system_power_capabilities)使用 Windows 10+ 的系统定义。与 [快速启动策略](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-admx-wininit)和本机偏好分别显示，策略为关闭时由本机选项决定。界面效果来自 [SystemParametersInfoW](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-systemparametersinfow)。查询[OneDrive 限制](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-system#disableonedrivefilesync)与游戏录制只读指定的二值配置。打开[系统设置](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)或[控制面板](https://learn.microsoft.com/en-us/windows/win32/shell/controlpanel-canonical-names)前会按当前卡片核对目标。

定向验证用 `VerifyInventory.ps1 -SystemOptionsOnly` 和 `python -m unittest test_system_options test_update_review test_component_review test_qt.WindowsToolsTests test_search_index.IndexReports`。界面检查用 `python verify_languages.py <输出目录> --system-options`，共享视图另跑 `--components` 和 `--update-status`。

### 系统补丁、更新历史与防护摘要

[F047](FEATURE_MATRIX.md#f047) 和 [F111](FEATURE_MATRIX.md#f111) 复用系统检查的账户与请求核对。基础查询限定 [Win32_QuickFixEngineering](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-quickfixengineering) 和 [Defender 状态](https://learn.microsoft.com/en-us/powershell/module/defender/get-mpcomputerstatus?view=windowsserver2025-ps) 的指定字段。只记录[自动更新](https://learn.microsoft.com/en-us/windows/deployment/update/waas-wu-settings)和[实时保护策略](https://learn.microsoft.com/en-us/defender-endpoint/troubleshoot-settings)的指定计算机值名有无命中，不读取服务器、规则正文或排除内容。未知状态保留为空缺。

用户确认后分别查询 [QueryHistory](https://learn.microsoft.com/en-us/windows/win32/api/wuapi/nf-wuapi-iupdatesearcher-queryhistory) 和[已安装软件更新](https://learn.microsoft.com/en-us/windows/win32/api/wuapi/nf-wuapi-iupdatesearcher-search)。固定查询前设置并回读 [Online 和 CanAutomaticallyUpgradeService](https://learn.microsoft.com/en-us/windows/win32/wua_sdk/iupdatesearcher-properties) 为假。两条请求独立限时和校验，历史事件只按 GUID 和版本号分组。同一 KB 存在多种映射或目录不完整时保留独立补丁记录。仅已安装项目中明确返回的 [IsUninstallable](https://learn.microsoft.com/en-us/windows/win32/api/wuapi/nf-wuapi-iupdate-get_isuninstallable) 进入可卸载筛选，重复身份使该次目录失效。系统设置仅使用[固定 URI](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)。

运行 `VerifyInventory.ps1 -UpdateReviewOnly`、`python -m unittest test_update_review test_component_review test_qt.WindowsToolsTests test_search_index.IndexFlow` 和 `python verify_languages.py <输出目录> --update-status`，共享页另跑 `--components`。更新代理由模拟样本提供，实际历史、离线目录和系统页面在测试机另验。

### Windows 组件与新用户预装对照

[F027](FEATURE_MATRIX.md#f027) 普通检查使用当前桌面账户的 [Get-AppxPackage](https://learn.microsoft.com/en-us/powershell/module/appx/get-appxpackage?view=windowsserver2025-ps) 和[直接依赖](https://learn.microsoft.com/en-us/uwp/api/windows.applicationmodel.package.dependencies?view=winrt-26100)，按包全名建立引用关系。系统签名和 Windows 移除限制分别判定。详情只使用核对过的软件包系列构造[应用设置入口](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)。

预装范围是[面向新用户的系列](https://learn.microsoft.com/en-us/powershell/module/dism/get-appxprovisionedpackage?view=windowsserver2025-ps)。仅外层单文件内的受限操作可在再次确认后调用 [FindProvisionedPackages](https://learn.microsoft.com/en-us/uwp/api/windows.management.deployment.packagemanager.findprovisionedpackages?view=winrt-26100)。固定读取，无包名、路径及自定义指令输入。账户、动作和本次请求绑定，最多 512 个唯一系列。取消、超出上限和不支持分别返回，结果仅驻留内存。

运行 `VerifyInventory.ps1 -ProvisionedAppsOnly`、`python -m unittest test_component_review test_search_index test_privileges` 和 `python verify_languages.py <输出目录> --components`。隔离测试不触发 UAC 或真实应用设置。

### 单文件启动诊断与快速命令行帮助

[F019](FEATURE_MATRIX.md#f019) 与 [F020](FEATURE_MATRIX.md#f020) 合并验证。[PyInstaller 单文件](https://pyinstaller.org/en/stable/operating-mode.html)运行时仍使用新的私有目录。界面只从 [Qt 资源](https://doc.qt.io/qt-6/resources.html)加载，省掉重复 QML 和[供工具使用的类型说明](https://doc.qt.io/qt-6/qtqml-modules-qmldir.html)。保留所需的模块、插件、四语和软件渲染回退。帮助正文从 inventory_cli.USAGE 嵌入宿主并由 verify_package.py 核对。三种帮助参数严格匹配，其余仍由同一解析器判断。

宿主用 [Windows 高精度计数器](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps)与 [Python 计时器](https://docs.python.org/3/library/time.html#time.perf_counter)对齐，时间戳仅影响诊断，异常或超出三分钟回退到 Python 起点。没有观察资料时只创建未启用的显示状态，按原流程持锁后建立持久标识。联网请求和摘要算法不变。复测方法见[启动计时](#启动计时)。

### 自选模型服务与逐次发送确认

[F115](FEATURE_MATRIX.md#f115) 复用 [F075](FEATURE_MATRIX.md#f075) 的固定摘要。model_service.py 只接受用户提供的 HTTPS [Chat Completions](https://platform.openai.com/docs/api-reference/chat/create) 兼容接口。每次批准只消费一次，工作线程校验目标、账户和已存副本，再核对地址解析结果。连接固定到核准的公开地址，保留域名和 [TLS 证书校验](https://docs.python.org/3/library/ssl.html#ssl.create_default_context)。不跟随重定向，不记录请求。配置用[当前账户 DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 和独立用途标识，沿用配置历史的底层保护方法。

可运行 `python -m unittest test_model_service test_qt.ExplanationBindingTests test_update_and_space.ScanExplanationTests` 和 `python verify_languages.py <输出目录> --model-service`。使用独立配置与模拟连接，不需要服务账号。

### 短时文件观察与逻辑卷速率

[F091](FEATURE_MATRIX.md#f091) 由 activity_engine.py 使用同一个目录句柄和 [GetFileInformationByHandleEx](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getfileinformationbyhandleex) 读取首层文件标识。采样前后核对目录、账户和排除规则。只对完整样本做比较，跨越保护边界时忽略该项。通过 [PDH 的语言无关计数器](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhaddenglishcounterw) 采集逻辑卷速率，首个样本保留空值。占用查询复用 WindowsFileLocks 的只读入口，前后验证同一文件。Qt 用任务身份、页面和代次隔离异步结果。

用 `python -m unittest test_folder_activity`、`python verify_languages.py <输出目录> --folder-activity` 检查。Windows 文件样本只在源码目录的临时子目录中创建，需支持文件标识的普通本机磁盘。

### 扫描提醒与只读报告

[F064](FEATURE_MATRIX.md#f064) 由 scan_reminders.py 计算本地时段并管理独立的 ScanReminder.json。首次启用从下次开始，首帧后按需启动 30 秒计时器。窗口之间同步跳过与延后，配置变更要求重读。确认前与完成时核对配置、时段、账户和扫描代次。模块只允许固定范围的 cache-scan，先验证返回的清理规则或系统存储分类，再生成不含路径的统计行。中止、组读取失败与迟到结果不写完成标记。没有后台计划任务。

用 `python -m unittest test_scan_reminders` 和 `python verify_languages.py <输出目录> --reminders` 检查模拟时钟、临时配置、停止、连续分组和导出。

### 浏览器配置档与隐私分类审阅

[F053](FEATURE_MATRIX.md#f053) 和 [F095](FEATURE_MATRIX.md#f095) 合并。范围见[隐私使用说明](USER_GUIDE.md#核对隐私记录)。`privacy-review` 仅接受固定来源、分类及本次请求号。账户、请求与界面范围同时核对，离页撤销。早停、过期和异常结果不写入历史。帮助页为固定 HTTPS 链接。

原生端复用缓存目录与只读文件元数据检查，遵循路径和登记排除规则。浏览器最多遍历 256 个目录、32 个配置档，单次遍历检查总量 32,000 项和 12 秒预算。Office 16.0 按应用计数，使用[登记值名称](https://learn.microsoft.com/en-us/dotnet/api/microsoft.win32.registrykey.getvaluenames?view=netframework-4.8)匹配编号，不读取值内容。登录类别没有引擎动作。

用 `VerifyInventory.ps1 -PrivacyReviewOnly`、`python -m unittest test_privacy_review` 和 `python verify_languages.py <输出目录> --privacy` 复核。夹具使用临时目录和模拟 Office 数据。

### Windows 系统存储与诊断数据审阅

[F077](FEATURE_MATRIX.md#f077) 与 [F078](FEATURE_MATRIX.md#f078)、[F093](FEATURE_MATRIX.md#f093) 共用 `WindowsStorage.cs` 的 15 个固定来源。只读 `cache-scan/managed` 不接受自选目录或清理规则。`system` 使用其中两项，规则版本为 `2026.12.27.3`。复用索引文件元数据和服务状态读取，DoSvc 运行时只查 `MSFT_DOCurrentStatus.CacheSizeBytes`，与[性能快照](https://learn.microsoft.com/en-us/powershell/module/deliveryoptimization/get-deliveryoptimizationperfsnap)的缓存总量口径一致。服务状态只查询，不主动启动。

Python 验证来源、顺序、状态、文件数、零值与只读约束，允许停止后的前缀。更新统计不重置选择。系统按钮只允许固定[设置页面](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings-app)和无参数的系统磁盘清理。查重在读取内容前排除受保护路径。缓存快照遇到嵌套诊断文件时拒绝生成回收凭据。

定向复核可用 `VerifyInventory.ps1 -WindowsStorageOnly`、`python -m unittest test_windows_storage` 与 `python verify_languages.py <输出目录> --managed`，使用本项目的 Qt 环境。

### Windows 搜索索引占用与重建提示

[F079](FEATURE_MATRIX.md#f079) `SearchIndex.cs` 只查询 WSearch 状态，从本机 64 位 Windows Search 登记读取数据位置，缺省时使用[默认索引目录](https://learn.microsoft.com/zh-cn/troubleshoot/windows-client/shell-experience/windows-search-performance-issues)。`StorageMetadata.cs` 核验固定盘和父目录，不跟随重解析点。以属性权限读取[文件长度和分配量](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_standard_info)，压缩或稀疏文件另读[压缩信息](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_compression_info)。实测与 [GetCompressedFileSizeW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getcompressedfilesizew) 对照。

普通请求遇到权限不足后，单文件允许用户另行确认 [F072](FEATURE_MATRIX.md#f072) 的受限只读动作。授权端不接收目录、文件名、命令或重建选项。普通端检查排除规则、账户、请求编号、两项固定文件顺序、查询位置和各字段。切换页签清空报告。

运行 `VerifyInventory.ps1 -SearchIndexOnly`、`-SystemProtectionOnly`、`-PrivilegesOnly`，定向检查 `test_search_index`、`test_system_protection`、`test_privileges`、`test_qt.WindowsToolsTests`。用 `verify_languages.py 输出目录` 分别加 `--index`、`--windows-tools`、`--tools` 和 `--protection`。真实 UAC 另在测试机核验。

### 模型族、分片与共享占用

[F076](FEATURE_MATRIX.md#f076) `ModelReview.cs` 在固定本机磁盘上读取 [Ollama 清单](https://github.com/ollama/ollama/blob/main/manifest/manifest.go)、[Hugging Face 快照和数据块](https://huggingface.co/docs/huggingface_hub/en/guides/manage-cache) 与 [ComfyUI 模型目录](https://github.com/Comfy-Org/ComfyUI/blob/master/folder_paths.py)。支持 `OLLAMA_MODELS`、`HF_HUB_CACHE` 和 `HF_HOME`，另选目录只改变 ComfyUI 根目录。解析 [weight_map 分片索引](https://huggingface.co/docs/transformers/main/big_models) 时只接受当前目录内的文件名。快照符号链接只解析[相对链接记录](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_reparse_data_buffer)，仅与同库已枚举的 blobs 匹配，不沿链接打开。

按[卷和文件 ID、链接数及文件长度](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getfileinformationbyhandleex)核算，未按摘要推断物理共享，也不校验权重内容。最多 25,000 个遍历项目、2,500 组，元数据单文件最多 2 MiB、累计 16 MiB，每组最多展示 48 个成员，另有全局预览预算。上限、损坏索引、链接和排除规则分别留痕。回收目录重建与 Shell 回调分开检查。前端验证明细与去重计数，详情绑定行号和路径。

定向检查使用 `test_model_families`、`VerifyInventory.ps1 -ModelsOnly`、`-CacheCoverageOnly`、`-ReviewSnapshotOnly` 和 `verify_languages.py 输出目录 --models`。缓存、文件整理、磁盘分析与语言的关联用例一并核对。测试只用生成的短文件，不依赖实际模型。

### 还原点查看与创建结果核对

[F037](FEATURE_MATRIX.md#f037) `SystemProtection.cs` 从本机 `root\default` 的 [SystemRestore](https://learn.microsoft.com/en-us/windows/win32/sr/systemrestore) 提供程序读取序号、名称、类型与创建时间。普通查询不会弹出 UAC。每次操作分别验证范围、桌面账户和请求编号，受限查询与创建使用独立的 [F072](FEATURE_MATRIX.md#f072) 固定操作。授权端不接收自由文本、脚本、路径或修改保护选项的参数。最多检查 1,024 条，返回最多 24 条，枚举截断时不提交创建。

[CreateRestorePoint](https://learn.microsoft.com/en-us/windows/win32/sr/createrestorepoint-systemrestore) 在系统跳过创建时仍可能返回成功。以本次专用名称和之前不存在的新序号为准。只提交一次，随后最多读取四次。清单不完整、旧序号、名称重复、回执与账户不匹配都不标成功。`system_protection.py` 校验结构与结果，历史只写此次请求。不会调用恢复、删除或启用保护的方法。

`VerifyInventory.ps1 -SystemProtectionOnly` 和 `-PrivilegesOnly` 使用普通权限进程并注入创建结果。运行 `test_system_protection`、相关权限和历史测试，以及 `verify_languages.py 输出目录` 的 `--protection`、`--history`、`--backup-files`、`--explorer`。在有快照的隔离 Windows 10／11 测试机上另验真实授权、拒绝、创建后列表与频率限制，不改系统默认频率。

### 普通权限启动与单项授权

[F072](FEATURE_MATRIX.md#f072) `BuildQt.ps1` 将未经提权的 Qt 单文件存为 .NET 启动程序的内嵌资源。两层[执行级别](https://learn.microsoft.com/en-us/windows/win32/sbscs/application-manifests)都为 `asInvoker`。遵循 [PyInstaller 单文件运行说明](https://pyinstaller.org/en/stable/operating-mode.html)，管理员进程不启动临时目录中的 Qt 程序。普通入口在当前用户私有临时目录运行界面，转交参数、退出码和原程序路径，退出后仅清理本次文件。`verify_package.py` 检查两层清单、程序资源和本机编译输入摘要。摘要用于检查是否打错包，发布方身份仍由签名独立验证。

`MachineActions` 通过三代进程关系复核原始 EXE。[按需授权](https://learn.microsoft.com/en-us/windows/win32/secbp/running-with-administrator-privileges)只接收固定动作与随机请求号。同一账户的本机命名管道核对两端进程。仅传目标指纹，授权端从本地清单独立识别唯一的系统孤立登记。系统确认默认取消。普通端先备份并锁住导出文件，重新核对账户、排除项和跟踪来源。授权端核对视图、登记修订和子项，使用登记事务移除单键，提交后复读。缺少完成回执不得标为成功。

定向验证使用 `VerifyInventory.ps1 -PrivilegesOnly`、`-ExplorerOnly`、`test_privileges`、`test_explorer` 及相关回执、跟踪、操作历史和发布渠道测试。`verify_languages.py 输出目录` 分别加 `--explorer`、`--tracked-recovery`、`--review`、`--account`。开发单文件可用 `--startup-report 报告.json --exit-after-startup --probe-privileges --check-tls` 只读核对账户、原始程序路径和 TLS，测试前核对两层清单。真实 UAC 取消、同账户授权、不同账户阻断与提权端确认仍需独立测试机。

### 从资源管理器定位软件

[F030](FEATURE_MATRIX.md#f030) `explorer_integration.take_launch` 在命令行清单、Qt 和诊断参数处理前提取且消费单独的 `--locate` 请求。只接受单个本机绝对路径。`Backend.prime_location` 保留待定位输入，清单返回后复用 `rescue`，切换目标时丢弃请求。应用内拖入仍使用 [F029](FEATURE_MATRIX.md#f029)。

`ExplorerMenu.cs` 通过父进程核对实际打包程序，命令行和键名不接受外部指定。基于 [Shell 文件关联](https://learn.microsoft.com/en-us/windows/win32/shell/fa-associationarray)和[单选静态菜单](https://learn.microsoft.com/en-us/windows/win32/shell/context-menu-handlers)，只管理 `HKCU\Software\Classes` 下 `SystemFileAssociations\.exe`、`SystemFileAssociations\.lnk` 及 `Directory` 的 `shell\ClearSweep.Locate`。检查系统级同名项。根键仅接受当前账户的标准 Classes 链接，下层链接拒绝。写入使用[事务登记](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regcreatekeytransactedw)和[单键撤回](https://learn.microsoft.com/en-us/windows/win32/api/winreg/nf-winreg-regdeletekeytransactedw)，失败不降级为逐条写入。核对归属、命令、类型、标签、父键记录和未知子项后再撤回。只清理由本次登记创建且已空的父键。提交后重读并[通知系统](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shchangenotify)。

定向检查 `VerifyInventory.ps1 -ExplorerOnly`、`test_explorer`、命令行和启动、账户、救援、操作历史相关测试。`verify_languages.py 输出目录` 分别用 `--explorer`、`--target` 和 `--rescue`。真实菜单验收需另在测试账户确认 Windows 10 与 11 下三种对象的显示及参数传递。

### 发布文件的三项校验

[F084](FEATURE_MATRIX.md#f084) `updates.verification_report` 校验本机路径、版本及文件身份，分别取得受限大小的清单和可选分离签名。`ReleaseProof.cs` 在同一个只读文件句柄上计算摘要和调用 [WinVerifyTrust](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust)。只接受零返回值，使用[本机缓存选项](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_data)，从[实际签名者](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-wthelpergetprovsignerfromchain)读取证书，随后释放验证状态。

独立签名使用 [SignedCms.CheckSignature](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.pkcs.signedcms.checksignature?view=netframework-4.8.1) 校验清单原始字节，仅接受单一签名者和 SHA-256、SHA-384 或 SHA-512 摘要。项目授权按签名证书 DER 的 SHA-256 指纹单独核对，未采用操作系统证书链作为发布授权依据。`ReleaseSigners` 初始为空。正式启用前需通过独立渠道确认签名证书与轮换策略，经审阅提交公开指纹，私钥留在发布环境之外的受控签名设施。网络附件不能添加受信证书。

定向检查 `VerifyInventory.ps1 -SignatureOnly`、`test_update_and_space.UpdateTests`、`test_update_and_space.BuildChannelTests`、桥接和卸载救援测试，界面使用 `verify_languages.py 输出目录 --build` 和 `--release-build`。开发包不请求对应清单，仍可显示本地摘要和 Windows 状态。

### 配置差异与逐项撤回

[F112](FEATURE_MATRIX.md#f112) `configuration.py` 将配置文件变为按列、显示开关、软件分组、收藏、排除项划分的差异。导入与撤回重新读取状态并校验预览。写入按配置锁、视图锁和引擎规则互斥锁的顺序执行。原生规则导入只接受预览内的子集，撤回只接受原记录中已新增且当前拼写一致的规则。两份存储分别保留结果，不承诺跨文件原子提交。

`config_history.py` 复用 `OperationJournal`，先持久化待核对记录，再写配置。差异使用 Windows 当前用户 [CryptProtectData](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 保存，仅在明确打开记录时[读取](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptunprotectdata)。校验操作编号、所属组、账户、时间、状态及每项数据。撤回前先将原记录对应项锁定，结果不明时不自动释放。历史列表和 HTML 报告仅用摘要。

定向复测 `test_configuration`、操作历史、视图、扫描状态和桥接回执测试，`VerifyInventory.ps1 -ScanRulesOnly`、`verify_configuration_ui.py 输出目录` 和 `verify_languages.py 输出目录 --history`、`--scan`。

### 按软件核对高级残留证据

[F090](FEATURE_MATRIX.md#f090) `advanced-evidence` 复用目标归属、扫描取消及排除规则，返回独立只读对象。非 MSI 项以本地安装目录为边界。复用服务依赖与运行状态，另查服务模块。交叉核对 32／64 位、用户与机器的 [COM 进程内](https://learn.microsoft.com/en-us/windows/win32/com/inprocserver32)和[进程外](https://learn.microsoft.com/en-us/windows/win32/com/localserver32)登记及[文件类型](https://learn.microsoft.com/en-us/windows/win32/shell/fa-file-types)的扩展名、打开命令、委托与 Shell 引用。合并同源同目标视图，过滤命令参数，不加载目标模块。

对已核对的 MSI 安装，枚举[组件](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msienumcomponentsw)与[客户端](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msienumclientsw)，仅对匹配产品读取[组件位置](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msigetcomponentpathw)。组件阶段限 8 秒、10 万个组件及每组件 64 个客户端。目录外的软件归属索引按需构建一次。用户取消、只读范围不完整和目标已变化分开处理。

定向复测 `VerifyInventory.ps1 -EvidenceOnly`、`test_qt.ScanLifecycleTests`、`test_compatibility.BridgeFailureTests` 以及 `verify_languages.py 输出目录 --evidence`、`--review`、`--scan`。

### 服务依赖与计划任务状态

[F041](FEATURE_MATRIX.md#f041) 复用 `startup-origins` 读取和归属判断，增加仅包含服务、任务状态的独立查询范围。服务由 [Win32_Service](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-service) 提供状态，以最小查询权限读取 [服务配置](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/ns-winsvc-query_service_configw)，区分直接服务名与加载顺序组。反向索引只使用已读取的直接名称。

读取本机[可见及隐藏的任务](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/nf-taskschd-itaskfolder-gettasks)，分别解析[任务状态](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/ne-taskschd-task_state)、[触发器](https://learn.microsoft.com/en-us/windows/win32/taskschd/taskschedulerschema-triggergroup-group)及[运行条件](https://learn.microsoft.com/en-us/windows/win32/taskschd/taskschedulerschema-settingstype-complextype)。桥接层对两种查询分别验证字段，拒绝命令参数、任务 XML 与可写标记。限制 512 个任务目录、4,096 个任务与 4,096 条结果。按系统目录和两项固定名称打开 MMC，未加入自动禁用路径。

定向复测 `VerifyInventory.ps1 -OriginsOnly`、`test_compatibility.BridgeFailureTests`、`test_qt.DesktopAccountTests` 内启动来源与控制台用例、`verify_languages.py 输出目录 --services` 与 `--origins`。

### 低频使用与本机观察

[F014](FEATURE_MATRIX.md#f014) 通过 [GetLastInputInfo](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getlastinputinfo) 跳过本会话空闲期，读取[前台窗口](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getforegroundwindow)、[进程编号](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getwindowthreadprocessid)与[程序路径](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-queryfullprocessimagenamew)，复核进程账户和窗口仍一致。采样前在文件锁内重读授权与隐藏状态。按带随机盐的登记、目录、版本和修订标识汇总，排除清单读取失败、路径冲突、归属不明和样本不足的情形。清空时重新核对本机文件，避免覆盖另一窗口的变化。低频分类仅用于图形界面，不扩充命令行语法。

定向复测 `test_usage_observation`、`test_qt.FilterTests`、`test_qt.RescueInputTests`、视图、清单导出和 `test_inventory_cli`，界面使用 `verify_languages.py 输出目录 --usage` 和 `--cli`。

### 按跟踪记录核对卸载与单个文件回退

[F034](FEATURE_MATRIX.md#f034) 在比较阶段仅为基线前不存在、完成后唯一匹配软件目录的新增普通文件采集原生标识。登记需要子进程与目录匹配或精确的 MSI 成功事件。动作前重读会话和标注，再由 `TrackedReview.cs` 核验账户、来源与登记修订、排除规则、目录共享及本机历史。回收前重新核验目录与文件身份、硬链接和更改时间。卸载、孤立登记备份和回收回执复用「操作与恢复」。

定向复测运行 `test_tracking_recovery`、相关跟踪和卸载流程测试、`VerifyInventory.ps1 -TrackingOnly`、`verify_languages.py 输出目录 --tracked-recovery`。`-TrackingRecycleOnly` 是单独的 Windows 实测，会将一个自建样本发往回收站。

### 同期安装、软件归属和首启续录

[F036](FEATURE_MATRIX.md#f036) 与 [F092](FEATURE_MATRIX.md#f092) 共用会话。仅在明确选择后，`install_observation.py` 用 [Windows 父进程编号](https://learn.microsoft.com/en-us/windows/win32/api/tlhelp32/ns-tlhelp32-processentry32) 和[创建时间](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes) 复核亲缘，先核对仍存活的父进程，再交叉检查子进程出生时刻、目录归属和排除范围。未关联的完整路径不落盘。`Bridge.cs` 在本次时段内匹配 [Windows Installer 1033 事件](https://learn.microsoft.com/en-us/windows/win32/msi/event-logging)，过滤失败、缺失身份与多条同名版本。

标注独立保存，写前读取原始会话与上次标注，内容、账户或对象不符则拒绝。导出包含标注，导入不生成本机权限。续录写入原批次和父会话编号，旧格式仍可浏览。复测 `test_install_observation`、`test_install_tracking`、`test_tracking_logs` 和 `test_qt.WindowCloseTests`。界面使用 `verify_languages.py 输出目录 --tracking`、`--tracking-logs`。

### 跟踪日志库与合并审阅

[F035](FEATURE_MATRIX.md#f035) `tracking_logs.py` 对本机与导入 JSON 分别校验类型、字段、数量、体积和对象身份。拒绝重复键、路径穿越、无效视图和混入指令的记录。合并保留全部会话，按对象归组显示，不覆盖冲突。导出封装原始会话和来源文件名。导入源只作为显示文本，不能用于启动、定位或回退。

`tracking_browser.py` 在后台读取列表、重验本机文件和写入新文件。离开时清空预览、丢弃晚到的回复。导出只使用审阅时的内容，目录和记录在确认框中可见。定向测试 `test_tracking_logs`、`test_install_tracking`、`test_qt.WindowCloseTests`，界面入口为 `verify_languages.py 输出目录 --tracking-logs` 和 `--tracking`。

### 安装前后变化跟踪

[F008](FEATURE_MATRIX.md#f008) `tracking_engine.py` 比较受限目录快照及四个[卸载登记来源](https://learn.microsoft.com/en-us/windows/win32/msi/uninstall-registry-key)，保留视图、身份和缺口。前后账户、范围与规则须一致。读取失败、数量或时间截断的范围内不宣称项目消失。会话日志按随机编号独立写入，原记录不覆盖。

`install_tracking.py` 用独立后台任务管理基线、打开、比较和保存。晚到的进度、取消后的完成回复和过期确认不能推进新会话。打开安装包仅接受本机 EXE/MSI，原生引擎重验账户、文件标识及规则后通过 [Windows Shell](https://learn.microsoft.com/en-us/windows/win32/shell/launch) 请求打开，不附带参数。进程号与创建时刻仅在可确认时返回。

定向复核 `test_install_tracking`、`test_qt.WindowCloseTests`、`test_compatibility.BridgeFailureTests`。界面验证使用 `verify_languages.py 输出目录 --tracking`，启动请求由测试替身接收。

### 恢复中心查找旧备份文件

[F004](FEATURE_MATRIX.md#f004) `backup_catalog.py` 在后台枚举应用自有目录中的固定名称，只取元数据，并与全部可读历史按类型和完整位置匹配。界面仅接收显示字段和本次查找的临时标识。定位时再次核对账户、目录链、文件身份和清单状态，只让资源管理器选中项目。刷新或离开页面时取消上次查找，丢弃晚到的响应。

定向复核 `test_qt.BackupFileTests`、分页和操作历史测试。界面用 `verify_languages.py 输出目录 --backup-files` 和 `--history`，测试只使用独立样本和模拟定位。

### 主题可读性和长标题确认框

[F018](FEATURE_MATRIX.md#f018) 与 [F085](FEATURE_MATRIX.md#f085) 一起核验。根据主题、玻璃和壁纸强度估计亮暗边界，选择兼顾侧栏、面板与工作区的前景色。衬底跟随壁纸进入动画，无需再解码壁纸，不更改主题配置或主色、光效色。确认框限制标题行数，原文过长时追加到可选中、可滚动的纯文本正文。

定向复核 `test_appearance.AppearanceTests.test_all_themes_keep_readable_ink_without_changing_primary_glow_or_wallpaper`、`verify_languages.py 输出目录 --themes` 和 `--theme-dialog`，以及 `verify_settings_rows.py 输出目录 --wallpaper-only`。离屏窗口按截图像素与逻辑窗口的尺寸比换算坐标，隐藏标签后对三个位置采样，记录最低对比度。该检查只覆盖抽样区域及模拟桌面，无法保证任意外部背景与窗口透明度下的阅读效果。

### 清理规则版本与历史核对

[F052](FEATURE_MATRIX.md#f052) 内置类别、候选范围或处理条件变化时，更新 `CacheReview.RuleVersion`，格式为年.月.日.当日修订序号。引擎把版本、页面和排序后的类别纳入审阅凭据。桌面端校验扫描与回收回执，确认期间锁定选择。操作历史只保存类别标识与版本，显示时按当前语言生成摘要，不能用新版规则推断历史选择。

定向复核 `test_update_and_space.CacheRuleTests`、`test_qt.CacheCoverageTests`、`test_qt.ActivityHistoryTests`、桥接回执检查与 `VerifyInventory.ps1 -CacheCoverageOnly`。界面可用 `verify_languages.py 输出目录 --coverage`、`--storage` 与 `--activity` 分别核对规则、确认与记录。

### 扫描依据与本机模型提交预览

[F075](FEATURE_MATRIX.md#f075) `scan_explanation.py` 将原始详情和可提交摘要分别构造。提交时核对同一个结果对象、内容、状态和扫描代次，预览只能消费一次。依据 [Ollama 接口](https://github.com/ollama/ollama/blob/main/docs/api.md) 先查询模型元数据，拒绝 [云端模型](https://docs.ollama.com/cloud) 标识及不明结构，再按预览生成的内容调用 [本机对话](https://docs.ollama.com/api/chat)。不自动读取或安装模型，不把请求和回复写入操作历史。

复验 `test_qt.ExplanationBindingTests`、`test_update_and_space.ScanExplanationTests` 和 `verify_languages.py 输出目录 --explanation`。界面同时涉及 `--review`、`--tools`、`--disk` 和 `--storage`。测试用独立回环服务或模拟回复，无需实际的模型服务。

### 厂商卸载工具与版本核对

[F032](FEATURE_MATRIX.md#f032) 新增 `vendor_guides.py` 与 `ui/VendorGuides.qml`。仅接受本地目录中的短标识，打开时重新查表。匹配依据为规范化的发布者、产品全名和已核实的版本系列。Office 共享主版本号，须另行核对产品年份。文档更新、链接复核及工具发布的时间分别保存。录入新规则时检查正式支持页、适用范围、例外、数据影响与来源日期，再运行 `test_qt.VendorGuideTests` 和 `verify_languages.py 输出目录 --guides`。

本批资料包括 [Office](https://support.microsoft.com/en-us/office/lifecycle/officeinstall/uninstall-microsoft-365-or-office-from-a-pc)、[Visual Studio](https://learn.microsoft.com/en-us/visualstudio/install/uninstall-visual-studio?view=vs-2022)、[.NET](https://learn.microsoft.com/en-us/dotnet/core/additional-tools/uninstall-tool-overview)、[Creative Cloud](https://helpx.adobe.com/download-install/apps/troubleshoot/download-failure/cc-cleaner-tool-installation-problems.html)、[AMD](https://www.amd.com/en/resources/support-articles/faqs/gpu-601.html)、[Zoom](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0065146)、[Java](https://www.java.com/en/download/help/uninstaller_toolfaq.html) 和 [Docker Desktop](https://docs.docker.com/desktop/uninstall)。

### 从窗口、文件和剪贴板定位软件

[F029](FEATURE_MATRIX.md#f029) 新增 `rescue_inputs.py`，仅对用户松开鼠标时命中的外部窗口使用 [WindowFromPoint](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-windowfrompoint) 和 [QueryFullProcessImageNameW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-queryfullprocessimagenamew)。读取前后复核顶层窗口、线程及进程，关闭查询句柄。窗口、[Qt 拖放](https://doc.qt.io/qt-6/qml-qtquick-droparea.html)与剪贴板共用既有原生定位。回执须与请求路径一致，部分清单不得返回可执行操作。未更改 Windows 消息过滤。复验 `test_qt.RescueInputTests`、`test_compatibility.NativeCompatibilityTests.test_target_window_belongs_to_owned_hidden_child`、`test_compatibility.NativeCompatibilityTests.test_qt_rescue_local_directory_exe_and_shortcut_never_select_an_action`，以及 `verify_languages.py 输出目录 --target` 和 `--rescue`。

### 命令行只读查询和清单导出

[F020](FEATURE_MATRIX.md#f020) 共用 `inventory_listing.py` 与原有导出格式。桥接只读请求跳过安装历史和图标缓存，仅读取上次完整观察中匹配的软件身份。命令行在启动 QML 前分流。桌面打包按 [PyInstaller 的无控制台行为](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html) 处理空标准流，通过 [Windows 标准句柄](https://learn.microsoft.com/en-us/windows/console/getstdhandle) 支持重定向。输出同目录临时文件，在复核账户后用 Windows 不覆盖的重命名提交。

执行 `BuildQt.ps1 -EngineOnly` 和 `python -m unittest test_inventory_cli test_qt.InventoryExportTests test_qt.InventoryViewTests test_qt.FilterTests test_qt.InventoryTimelineTests test_qt.InventoryDetailsTests test_qt.HiddenListingTests`。使用 `verify_languages.py <输出目录> --cli` 和 `--export` 检查四语交互。用非提权单文件测试构建核对 PowerShell 示例与返回码，正式权限清单单独静态验证。

### 本机诊断报告与硬件盘点

[F096](FEATURE_MATRIX.md#f096) 与 [F108](FEATURE_MATRIX.md#f108) 共用分项预览。硬件按需读取 [处理器](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-processor)、[物理内存](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-computersystem)和[显示控制器](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-videocontroller)。存储分别查询 [MSFT_PhysicalDisk](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/msft-physicaldisk) 与 [Win32_LogicalDisk](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-logicaldisk) 的本地固定卷。原生只返回枚举和数值，桥接层拒绝额外字段、无效范围与超量结果。两类探测各有 12 秒上限。操作统计按已知状态聚合，跳过备份发现。

取消、刷新及关闭均丢弃过期回复。保存前核对预览内容和当前操作账户。执行 `BuildQt.ps1 -EngineOnly`、`python -m unittest test_qt.DiagnosticReportTests test_qt.PagedHistoryTests test_compatibility.BridgeFailureTests test_qt.WindowCloseTests` 与 `verify_languages.py <输出目录> --diagnostics`，用 `--build` 和 `--release-build` 复核原启动诊断入口。

### Windows 工具与常用入口

[F048](FEATURE_MATRIX.md#f048) 按微软的 [Windows 设置 URI](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings) 和 [控制面板规范名称](https://learn.microsoft.com/en-us/windows/win32/shell/controlpanel-canonical-names) 定义 14 个固定入口，保留原入口及启动管理调用位置。页面搜索和 Ctrl+K 复用同一张表。系统目录通过 GetSystemDirectoryW 获取。偏好按需载入，写入前核对账户、格式与当前收藏顺序，在文件锁内原子保存。

运行 `python -m unittest test_qt.WindowsToolsTests test_qt.MaintenanceFlowTests test_qt.ShellCatalogTests test_qt.DesktopAccountTests.test_windows_startup_disabled_is_a_registration_and_recheck_does_not_drift`。用 `verify_languages.py <输出目录> --windows-tools` 和 `--tools` 检查四语布局与相邻入口。

### 桌面集成来源与备份

[F042](FEATURE_MATRIX.md#f042) 通过 [SendTo 已知文件夹](https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid)、[ShellEx 登记](https://learn.microsoft.com/en-us/windows/win32/shell/handlers)和 [InprocServer32](https://learn.microsoft.com/en-us/windows/win32/com/inprocserver32) 只读核对当前用户与系统的 64 位登记。登记枚举范围为 Classes 下的直接文件类、Directory 和 LibraryFolder 的 Background、SystemFileAssociations、Applications 子类以及图标覆盖处理程序。共用启动来源的唯一软件目录与程序匹配。上限为 16,384 个类与 4,096 行结果。

备份按同一范围重新找到源项，复核内容、账户、排除和备份目录身份。只导出所选登记子树或已识别的单个发送到入口，文件和登记快照限制为 1 MiB。原有移除白名单没有扩大。

运行 `VerifyInventory.ps1 -ShellOnly`，另测 `-OriginsOnly`、`-ScanRulesOnly`。执行 `python -m unittest test_qt.ShellCatalogTests test_qt.MaintenanceFlowTests test_qt.ScanLifecycleTests test_compatibility.BridgeFailureTests` 与 `verify_languages.py <输出目录> --shell`，用 `--tools` 复核相邻工具。

### 启动项备份批次

[F101](FEATURE_MATRIX.md#f101) 在 Qt 后端创建每次运行的批次编号。原生引擎写入可选的批次、UTC 保存时间和校验信息，保留原有 XML 格式及恢复摘要。读取时不重写旧记录，不使用复制文件后的修改时间推算批次。索引只改变显示顺序，单项恢复仍重新核对账户、路径、内容和冲突。

用 `VerifyInventory.ps1 -RecoveryOnly`、`python -m unittest test_qt.StartupBatchTests test_qt.DesktopAccountTests` 和 `verify_languages.py <输出目录> --batches` 检查。共用下拉菜单改动另测 `--startup-state` 和 `--origins`。

### 启动来源与软件归属

[F010](FEATURE_MATRIX.md#f010) 复用普通启动入口和安装登记，RunOnce 仅加入查询。读取范围参考 [Run 与 RunOnce](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys)、[计划任务枚举](https://learn.microsoft.com/en-us/windows/win32/taskschd/taskfolder-gettasks)、[登录触发器](https://learn.microsoft.com/en-us/windows/win32/taskschd/logontrigger)和 [Win32_Service](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-service)。引擎只连接本机，按触发器与动作组合读取。任务 XML 禁止 DTD，最多 512 个任务文件夹、4,096 个任务和 4,096 行结果，受限时反馈覆盖范围。任务 XML 和命令参数不返回界面。

用 `VerifyInventory.ps1 -OriginsOnly` 检查归属、账户和隔离 RunOnce。运行 `python -m unittest test_qt.DesktopAccountTests test_qt.ScanLifecycleTests test_compatibility.BridgeFailureTests`、`verify_languages.py <输出目录> --origins`。另用 `--startup-state` 和 `--account` 复核受影响的启动项管理与账户入口。

### Windows 启动状态

[F089](FEATURE_MATRIX.md#f089) 按用户范围和入口来源分别读取 Explorer 的 StartupApproved 标记。系统入口参考微软的[启动应用说明](https://support.microsoft.com/en-us/windows/experience/startup-boot/configure-startup-applications-in-windows)和[设置 URI](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings)。二进制标记来自[格式观察](https://4n6.be-binary.de/en/artifacts/windows/autostart-registry/)，按保守规则只读识别，不能当作稳定的公开接口。缺失与无法识别分开处理。

用 `VerifyInventory.ps1 -RecoveryOnly` 验证隔离的标记、启动项和备份。运行 `python -m unittest test_qt.DesktopAccountTests` 与 `verify_languages.py <输出目录> --startup-state`。另用 `--account` 验证账户和备份的交互。

### 软件版本排序

[A22](QUALITY.md#a22) 使用清单中已有的版本字符串，不影响自身更新检查。先对同值应用按名称和登记标识稳定排序，再分别处理数字版本、文本版本和空值，最后沿用现有分组逻辑。

执行 `python -m unittest test_qt.FilterTests test_qt.InventoryViewTests`。用 `verify_languages.py <输出目录> --versions` 检查四语下拉菜单和版本列，`--dates` 检查最近安装，`verify_store_ui.py <输出目录>` 检查商店分类的排序、确认和返回。

### 空间管理语言和布局

[A19](QUALITY.md#a19) 用完整消息格式化扫描计数、分组信息和回收状态，确认框先翻译模板再插入路径与容量。保留原始清单和保存的操作信息。

在隔离目录运行 `python verify_languages.py <输出目录> --storage`，覆盖八个子页、规则、模拟结果、取消和焦点返回。`--coverage` 检查统计范围。按 100% 与 150% 分别设置 `QT_SCALE_FACTOR`。脚本拦截提交，不会清空回收站或剪贴板。

### 磁盘快照中的名称和身份

[A18](QUALITY.md#a18) 的新快照在原结构上可选记录目录身份、大小写规则和条目标识。仅在普通目录中对可保存的完整顶层条目补查文件属性。依据卷、文件号、创建时间和类型计算标识，排除硬链接和有歧义的映射。旧快照不回写。比较信息只供显示，不赋予任何文件操作权限。

运行 `python -m unittest test_update_and_space.SpaceTests` 和 `python verify_languages.py <输出目录> --disk`。验证改名、部分覆盖、身份缺失和 100 行展示上限。

### 构建渠道与校验

[A17](QUALITY.md#a17) 的默认构建渠道为开发版。构建时 `make_version.py` 写入 Windows 版本资源和包内的 `build-info.json`。获取得到时记录提交号和已跟踪文件的修改状态。构建归档无需安装 Git。源码运行不读取上次打包留下的元数据。启动卡片、标题、关于页和诊断使用相同的渠道。数字版本始终来自 `app_meta.VERSION`。

运行 `python -m unittest test_update_and_space.BuildChannelTests test_update_and_space.UpdateTests test_startup_feedback`。用 `python verify_languages.py <截图目录> --build` 和 `--release-build` 检查两种渠道下的四语界面。用 `python verify_package.py` 核对包内信息、Windows 资源和启动脚本。开发版带专用标记，选取这种文件时跳过官方校验，不显示验证成功。任何渠道标记都不能代替文件比对或签名。

### 缓存统计范围

[A16](QUALITY.md#a16) 使用 `CacheReview.Coverage` 对浏览器、社交账户、AI 运行时及匹配文件按上限多探测一项。引擎在 `coverage` 中返回截断或读取失败的来源，在行上单独标记 `measured`。Qt 分开汇总已测大小和可勾选候选，不从被截断的账户集合推算其他内容。只有数量超限的位置提供独立的磁盘分析入口。停止或超时继续沿用 A07 的只读处理。

运行 `.\BuildQt.ps1 -EngineOnly` 与 `.\VerifyInventory.ps1 -CacheCoverageOnly`，再用临时配置运行 `python -m unittest test_qt.CacheCoverageTests test_qt.ScanLifecycleTests test_compatibility.BridgeFailureTests test_update_and_space.CacheRuleTests`。用 `python verify_languages.py <截图目录> --coverage` 检查范围弹层、零值与缺失值、类别统计、窄窗页签和分目录跳转。

### 多窗口设置保存

[A15](QUALITY.md#a15) 让 `Appearance.save` 和软件视图复用 `operations.settings_lock`，各自锁定对应的设置文件。外观保存时在锁内重新读取、校验并迁移旧配置。用 `_saved` 记录本窗口上次成功保存的预览值，`_merge_preferences` 只合入本窗口之后改动的字段。颜色逐底色合并，独立壁纸逐主题和字段合并，窗口坐标和尺寸作为一组。恢复默认和导入主题显式替换各自范围内的值。原子写入成功后才更新基准，其他窗口继续显示自己的预览。

定时保存不等待锁，显式保存最多等待 250 毫秒。锁被占用时每隔 300 毫秒重试，最多 3 次。解析或写入失败后保留原文件和待保存修改，重试时重新读取磁盘。详见[保存与冲突规则](USER_GUIDE.md#多窗口设置保存)。

在临时配置下运行 `python -m unittest test_appearance test_qt.InventoryViewTests test_configuration.ConfigurationTests.test_failed_rule_write_and_busy_view_do_not_apply_changes`。用 `python verify_languages.py <截图目录> --preferences` 打开两个 Qt 测试窗口，检查主题与紧凑列表的交替保存、四语失败提示和重试、关闭前记住窗口位置。分别设置 `QT_SCALE_FACTOR=1` 和 `1.5` 复测窄窗布局。

### 软件清单导出

[A14](QUALITY.md#a14) 在选择格式时按 `Backend._filtered` 的顺序提取各行的字段值。保存回调只使用已提取的行，避免等待文件选择或覆盖确认时受到刷新影响。`operations.py` 的 `inventory_csv_row` 和 `inventory_html_row` 共用列表日期及依据。CSV 保持前 15 列兼容，所有列经过公式前缀保护。HTML 只取摘要字段，不写入完整登记标识。桌面软件沿用引擎的登记 ID，商店应用沿用包全名。

在临时配置下运行 `python -m unittest test_qt.InventoryExportTests test_qt.InventoryTimelineTests test_qt.FilterTests test_qt.InventoryViewTests`。用 `python verify_languages.py <截图目录> --export` 检查四种界面语言下的格式菜单、保存框与实际文件。另用 PowerShell 的 `Import-Csv -LiteralPath <文件路径>` 核对中文、引号、换行、同键不同视图及原始日期字段。

### 软件身份与发现时间

[A13](QUALITY.md#a13) 将时间记录集中到 `inventory_timeline.py`。原生清单明确返回空警告列表才参与比较。登记 ID 区分账户范围、视图和卸载键，只有同一登记在相邻两次完整清单中都存在时才比较产品。两个 MSI 产品码都可用时优先核对产品码。其余情况比较名称、发布者和目录的规范化摘要。若显示名或末级目录包含明确的版本号，结合发布者等信息判断是否连续升级。仅用于日期归属，不改变卸载、收藏或清理的目标核验。

时间文件第 2 版将当前记录和归档分开。旧文件缺少产品依据，迁移时以旧清单最近一次出现过的登记为基线，单独归档原始记录。锁定、账户校验或原子保存失败时不提交本轮发现日期。活动日期的取值、来源和星号由同一函数决定。原始申报日期与登记更新时间保持独立。

运行 `python -m unittest test_qt.InventoryTimelineTests test_qt.InventoryDetailsTests test_qt.FilterTests test_qt.InventoryViewTests`，再用 `python verify_languages.py <截图目录> --dates` 检查四种语言的日期列、悬停说明和分类切换。使用隔离数据目录，避免改写日常使用的时间文件。

### 关窗与队列状态

[A12](QUALITY.md#a12) 由 `Backend.requestClose()` 区分未确认的操作、只读任务、进行中的写操作和运行中的队列。单项操作通过 `closingAction` 显示当前任务。队列在启动前写入「卸载中」并登记操作历史。写入失败时不得启动，已启动的操作无法保存结果时将当前行改为「待核对」并暂停。重开时把遗留的「卸载中」按同一规则显示。工作线程的回执需与当前任务的信号源、操作名称同时匹配。

收到 [Qt 会话结束通知](https://doc.qt.io/qt-6/qguiapplication.html#commitDataRequest) 时直接请求暂停队列，不阻止系统结束会话。恢复判断依赖启动前保存的记录，不能假定退出前一定收到最后一次回执。

在隔离的用户数据目录下运行 `python -m unittest test_qt.WindowCloseTests test_qt.UninstallQueueTests`。用 `python verify_languages.py <截图目录> --closing` 验证标题栏、关窗、最小化、暂停、模拟系统结束和重开提示。涉及软件管理工具栏、队列或历史时，分别补跑 `--uninstall`、`--review`、`--history`。使用模拟卸载回执，避免启动真实卸载器。

### 操作账户与启动项

1. 运行 `.\BuildQt.ps1 -EngineOnly` 和 `.\VerifyInventory.ps1 -AccountOnly`。验证程序单独编译，用带随机标识的 HKCU 临时键代替 Run，用自建目录代替用户启动文件夹。测试同账户、不同 SID、系统服务身份、旧文件所有者、备份冲突与还原。正式引擎不包含这个临时键。
2. 在有 Windows 桌面的会话下运行 `python -m unittest test_qt.DesktopAccountTests test_appearance.AppearanceTests.test_account_gate_does_not_read_personal_settings_or_save_while_unverified`。Qt 进程、请求中的账户和引擎分别核对，缺失或失配时拒绝执行。只读账户探测使用 `store-account`。测试读取实际账户及启动项清单，不修改真实启动项。
3. 将 `QT_QPA_PLATFORM` 设为 `offscreen`、`QT_QUICK_BACKEND` 设为 `software`。分别用 `QT_SCALE_FACTOR=1` 和 `1.5` 运行 `python verify_languages.py <截图目录> --account` 和 `--uninstall`，每次使用独立目录。脚本模拟账户失配、桌面未就绪及重试结果，截图使用示例身份。商店确认框使用 `python verify_store_ui.py <截图目录>`。
4. 打包后运行 `python verify_package.py`。静态检查覆盖账户模块、Qt 资源、引擎及权限清单。真正的提权验证需在 Windows 10、11 的隔离测试环境分别使用同账户管理员和标准用户加另一管理员凭据，另测无法获取桌面账户。核对清单、启动项、缓存、历史、备份与还原，确认不匹配时不更改任一用户的数据。记录结果时去掉真实账户名、SID 和路径。

### 恢复前的备份检查

[A11](QUALITY.md#a11) 共用 `StartupStore.Review` 核对禁用项、启动管理和恢复入口。新 XML 保存格式版本和内容摘要，旧记录保留所有者检查，并在恢复时比对本次审阅的摘要。目录预检复用 `FileBackups.Fingerprint`。Qt 切换记录时取消只读检查并丢弃旧回执。含独立目录的检查最多等待 300 秒，其他检查为 8 秒。超时不会放行恢复。

1. 在 Windows 桌面运行 `.\BuildQt.ps1 -EngineOnly` 和 `.\VerifyInventory.ps1 -RecoveryOnly`。测试版用临时目录、模拟快捷方式文件及随机命名的 HKCU 测试键，还原后核对原始内容和注册表值类型，不使用真实 Run 键或用户启动目录进行写入。
2. 运行 `python -m unittest test_qt.OperationJournalTests test_qt.DesktopAccountTests test_compatibility.NativeCompatibilityTests.test_background_backup_probe_reads_final_result_and_honors_stop test_compatibility.NativeCompatibilityTests.test_real_probe_in_qt_worker_delivers_missing_backup_and_does_not_allow_restore`。检查历史归属、过期确认、真实后台引擎和缺件拦截。
3. 使用上面的 Qt 离屏环境分别运行 `python verify_languages.py <截图目录> --account` 与 `python verify_languages.py <截图目录> --history`，用独立目录核对两档缩放、四种语言下的提示、重新核对、打开目录和取消确认。

### 刷新、取消和部分结果

先用 `.\BuildQt.ps1 -EngineOnly` 构建原生引擎。扫描相关检查使用临时目录及隔离配置，回收和登记变更只核对可用状态与确认流程。

1. `python -m unittest test_qt.ScanLifecycleTests test_qt.MaintenanceFlowTests test_qt.UninstallFlowTests test_compatibility.BridgeFailureTests test_compatibility.WorkerRecoveryTests.test_real_directory_stop_on_delivery_then_refresh_same_path` 检查失败、超时、迟到回复、目标和规则变化。真实目录用例等待工作线程完成，先发出停止请求，再由 Qt 处理已排队的结果。
2. `python -m unittest test_qt.UninstallQueueTests.test_batch_cancel_preserves_completed_groups_and_locks_partial_group test_qt.UninstallQueueTests.test_batch_late_stop_and_failed_rescan_revoke_only_stale_choices test_qt.UninstallQueueTests.test_batch_groups_share_evidence_and_revalidate_independent_ticks test_update_and_space.SpaceTests.test_old_disk_scan_signals_and_scan_limit_cannot_enable_recycle` 检查批量审阅交接、磁盘扫描和旧信号隔离。
3. 在离屏软件渲染下分别用 100% 和 150% 缩放运行 `python verify_languages.py <截图目录> --scan`。四种语言均实际按 F5、取消并点击「重新扫描」，不启动清理。关联的批量审阅、专项扫描和磁盘页分别用 `--review`、`--tools`、`--disk` 验证。

### 其他定向验证

修改桌面卸载确认时，先运行 `.\BuildFixtures.ps1` 和 `.\BuildQt.ps1 -EngineOnly`。运行 `python -m unittest test_qt.DesktopConfirmationTests test_qt.DesktopEngineTests test_qt.UninstallFlowTests test_qt.UninstallQueueTests.test_changed_registration_is_never_launched test_qt.UninstallQueueTests.test_queue_rejects_in_place_change_and_ambiguous_or_partial_refresh`。原生测试只对带唯一标记的 HKCU 临时登记和自建卸载器发起卸载。用 `python verify_languages.py <截图目录> --uninstall` 分别检查 100% 和 150% 缩放下的同名行、详情、取消、变更提示和窄窗布局。该界面脚本拦截实际提交。救援与重试界面使用 `--rescue`。

修改批量审阅范围或关联回执时，先构建引擎。运行 `.\VerifyInventory.ps1 -ReviewSnapshotOnly` 和 `python -m unittest test_qt.UninstallQueueTests test_qt.OperationJournalTests test_qt.OperationErrorTests test_compatibility.BridgeFailureTests.test_recycle_receipts_must_match_confirmed_roots test_compatibility.NativeCompatibilityTests.test_nested_recheck_cannot_expand_scope_or_ignore_a_stale_child`。用 `python verify_languages.py <截图目录> --review` 和 `python verify_languages.py <截图目录> --history` 检查共享路径、取消确认、关联备份、导出隐私及窄屏布局。离屏截图需有实际内容，脚本会检查空白画面。

修改回收前的目标复核时，运行 `.\VerifyInventory.ps1 -ReviewSnapshotOnly`。它使用临时目录验证同名替换、同体积改写、增删子项、占用、规则变化和回收回调，不会移动文件到回收站。重新构建引擎后，运行 `python -m unittest test_compatibility.NativeCompatibilityTests.test_review_stamp_survives_bridge_and_blocks_stale_backup test_qt.OperationErrorTests test_update_and_space.CacheRuleTests.test_migrated_social_cache_is_scoped_and_account_data_is_protected`，核对提交、备份拦截及缓存规则。批量交接和部分失败回执见 `test_qt.UninstallQueueTests`。

修改残留目录保护或历史归属时，使用 `./VerifyInventory.ps1 -ResidualProtectionOnly` 验证临时历史、目录范围和过期勾选，使用 `./VerifyInventory.ps1 -ScanRulesOnly` 核对排除规则和模拟回收回调。修改原生引擎后先运行 `./BuildQt.ps1 -EngineOnly`，再运行受影响的 Python 测试。历史冲突的只读状态与语言切换见 `test_qt.MaintenanceFlowTests`。

按需选用以下命令。单元测试可用 `模块.测试类.测试方法` 指定用例。改动涉及综合界面脚本覆盖的整套流程时，可以运行该脚本。

```powershell
.\BuildFixtures.ps1
.\.venv-qt\Scripts\python.exe -m unittest test_qt test_appearance test_startup_feedback test_compatibility test_update_and_space
.\.venv-qt\Scripts\python.exe verify_package.py
.\.venv-qt\Scripts\python.exe verify_layout.py verification-layout
.\.venv-qt\Scripts\python.exe verify_glass_ui.py verification-ui
.\.venv-qt\Scripts\python.exe verify_settings_rows.py verification-settings
```

`verify_core_workflow.py` 只处理自身带 GUID 标记的目录和 HKCU 登记，验证回收站与注册表备份恢复。它会创建并恢复专属测试数据，不使用真实第三方软件作为卸载目标。

`verify_uninstall_queue.py` 创建两份带唯一标记的测试软件和独立队列数据。它验证登记变化拒绝启动、真实串行顺序、清单刷新、路径仍有关联已安装软件时的保护，以及卸载后的共享路径汇总、独立勾选、真实回收和恢复。运行前用 `BuildFixtures.ps1` 编译测试软件。

商店应用变更用 `python -m unittest test_qt.StoreUninstallTests` 和 `python verify_store_ui.py <截图目录>` 验证账户、包身份、确认框与结果状态。PowerShell 测试替换 Appx 命令，真实环境可另做只读清单核验。

配置迁移变更用 `python -m unittest test_configuration test_qt.InventoryViewTests` 和 `.\VerifyInventory.ps1 -ScanRulesOnly` 核对视图、文件与规则版本。运行 `python verify_configuration_ui.py <截图目录>`，在临时配置下检查搜索、范围选择、导入预览、取消和实际视图刷新。

分主题壁纸变更用 `python -m unittest -k wallpaper test_appearance` 检查旧版配置、主题隔离、导入导出和异常图片。用 `python verify_settings_rows.py <截图目录> --wallpaper-only` 在临时配置下检查搜索直达、壁纸切换、移除、强度和原图失效。在 Windows 下分别设置 `QT_SCALE_FACTOR` 为 `1` 和 `1.5`，使用不同的截图目录。更改配置结构时运行 `python verify_startup_animation.py` 核对启动卡片的主题读取。重新构建后运行 `python verify_package.py` 核对界面资源、启动脚本和 JPEG、WebP 解码插件。

MSI 变更可运行 `python -m unittest test_qt.MsiFlowTests` 与 `python verify_msi_ui.py <截图目录>`，覆盖入口、权限、确认、取消和历史。真实 Windows 可核对产品、组件和新旧登记，实际维护仅针对已准备的测试产品执行。

MSI 卸载后的残留审阅按 [A08](QUALITY.md#a08) 验证。卸载前记录安装范围和原目录身份，卸载后用当前账户的 Windows DPAPI 保护核验记录。审阅和实际操作时重新查询 [MSI 产品信息](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msigetproductinfoexw)并[枚举安装实例](https://learn.microsoft.com/en-us/windows/win32/api/msi/nf-msi-msienumproductsexw)。跨账户查询被拒绝或结果不完整时保留只读。

```powershell
.\VerifyInventory.ps1 -MsiResidualOnly
.\VerifyInventory.ps1 -ReviewSnapshotOnly
.\VerifyInventory.ps1 -ResidualProtectionOnly
python -m unittest test_qt.MsiFlowTests test_qt.UninstallFlowTests test_qt.UninstallQueueTests.test_msi_receipt_survives_reopening_only_for_its_own_queue_group test_compatibility.BridgeFailureTests.test_inconsistent_msi_receipts_never_reach_review test_compatibility.NativeCompatibilityTests.test_generic_installer_is_never_a_residual_or_removal_proof
python verify_languages.py <截图目录> --review
```

使用当前构建的引擎。MSI 专项在测试编译中模拟安装上下文和枚举结果，在临时目录中检查原目录身份、同名替换和凭据失效。离屏界面以 100% 和 150% 缩放分别检查四种语言。实机提升权限后枚举全部账户和卸载专用测试产品需另行验收。

文件占用与重试变更可运行 `python verify_lock_ui.py <截图目录>`。真实 Windows 验收运行 `BuildFixtures.ps1` 后执行 `python verify_file_locks.py <测试目录>`。该脚本创建专属登记和占用窗口，核对文件未变化、占用释放、待重启拦截及登记变化后的复核。

卸载救援、MSI 和占用重试的多语言界面用 `python verify_languages.py <截图目录> --rescue` 检查。分别设置 `QT_SCALE_FACTOR=1` 和 `1.5`，使用不同的截图目录。脚本在临时配置和日志目录下模拟登记、维护操作、重试复核和进程结果，检查按当前路径刷新、窄窗操作区、禁用状态、确认取消与报告反馈。配合 `python -m unittest test_qt.MsiFlowTests` 核对退出代码、原始错误和旧记录拦截。

操作历史与恢复中心用 `python verify_languages.py <截图目录> --history` 检查。分别设置 `QT_SCALE_FACTOR=1` 和 `1.5`，在不同目录保存截图。脚本用临时记录和模拟核验结果检查跨语言搜索、同名目标隔离、关联备份、取消恢复、报告显隐与覆盖确认，结束时逐字节比对原记录。只在临时目录写入测试报告。用 `python -m unittest -k language test_appearance` 和 `python -m unittest test_qt.OperationJournalTests` 检查语言模板、旧记录处理及备份身份限制。

[A09 历史分页](QUALITY.md#a09)使用内存索引，保留现有 `Operations` 文件格式。超过 250 条记录时由 Qt 工作线程读取。单次读取同时生成按操作组和按备份筛选的索引。分页只用于最后的列表显示。关联组要按目录范围筛选回执，避免把同次回收中无关的路径写入报告。

运行 `python -m unittest test_qt.PagedHistoryTests test_qt.OperationJournalTests test_qt.UninstallQueueTests.test_nested_receipts_are_scoped_to_each_group_and_export_hides_paths`，核对 249、250、251、1000 条边界、跨页导出、旧备份查询、坏记录计数及过期回复。上面的 `--history` 检查还会实际点击翻页、复制编号、按 F5 和导出 HTML。复制使用模拟剪贴板。等待索引完成时运行 Qt 事件循环，避免轮询阻塞 Python 后台读取。

[A10 操作记录](QUALITY.md#a10)在用户确认后先保存「待核对」。六类空间回收使用 `receipts=true`，按 Windows 已完成的项目回传。两类登记操作使用 `receipt=true`，在导出后、再次核对原键前记录备份路径和摘要。未请求回执的旧调用方仍收到文本。Python 核对账户、目标和返回字段。未取得可信结果时禁止推断成功或自动重试。

在 Windows PowerShell 中运行 `.\BuildQt.ps1 -EngineOnly` 后执行 `python -m unittest test_qt.ActivityHistoryTests test_compatibility.BridgeFailureTests test_compatibility.NativeCompatibilityTests.test_activity_engine_does_not_claim_receipts_for_rejected_targets`。覆盖部分回收、备份后失败、异常回执、历史写入失败、报告脱敏和引擎拒绝无效目标。用 `.\VerifyInventory.ps1 -DesktopCleanupOnly` 模拟回收站与剪贴板操作，避免改动用户数据。上述 `--history` 检查也覆盖部分完成、不可撤销提示和四语报告。

磁盘占用和快照对比用 `python verify_languages.py <截图目录> --disk` 检查。先构建 Windows 引擎，分别以 `QT_SCALE_FACTOR=1` 和 `1.5` 运行，截图目录分开。脚本扫描临时目录，检查路径、逐级浏览、聊天数据只读、回收确认取消、四语切换和 105 项变化的排序与显示。通过控制后台结果送达顺序验证取消，再用受限扫描核对没有共同项目时的提示。配合 `python -m unittest -k snapshot -k partial_history -k cancelled_and_limited -k totals_drill_down -k path_exclusions -k large_file_changed test_update_and_space.SpaceTests` 验证统计、旧版基线、排除范围与文件变更保护。

界面语言变更用 `python -m unittest -k language test_appearance` 检查译文、占位符、偏好保存与主题隔离。用 `python -m unittest test_qt.UninstallFlowTests.test_localized_prompts_preserve_raw_target_and_cancel` 检查操作提示。把 `QT_SCALE_FACTOR` 分别设为 `1` 与 `1.5`，运行 `python verify_languages.py <截图目录>`，用独立目录核对设置、跨语言搜索、清单、启动项和模拟卸载取消。脚本使用临时数据并禁用后台操作。

队列和残留界面变更可单独运行 `python verify_languages.py <截图目录> --review`，分别使用 `QT_SCALE_FACTOR=1` 和 `1.5`。测试使用临时队列和模拟扫描结果，核对共享路径、证据、窄窗按钮边界、从设置切换语言再返回时的选中状态，以及取消确认后的队列文件。用 `python -m unittest test_qt.UninstallQueueTests test_qt.UninstallFlowTests` 检查暂停、继续和卸载结果。

专项扫描和系统工具界面变更用 `python verify_languages.py <截图目录> --tools`，分别设置 `QT_SCALE_FACTOR=1` 和 `1.5`，使用不同的截图目录。脚本在临时配置中核对查找草稿、刷新、扫描取消、诊断详情、确认框和驱动包目录选择，模拟 Windows 工具调用和登记操作。用 `python -m unittest test_qt.MaintenanceFlowTests test_compatibility.NativeCompatibilityTests.test_keyword_search_preserves_real_unicode_evidence` 检查结果分类和只读限制，并通过已构建的引擎搜索临时文件。

`ui_strings.py` 按界面原文保存英文、日文译文。格式化前先翻译模板，再填入原始名称、路径和命令。已有队列文件和 Windows 引擎返回的消息通过 `review_text` 在显示时匹配，专项扫描的范围和依据用 `maintenance_text` 处理，保留原始状态用于判断。新增功能搜索入口时同步补充各语言的关键词和标题。

启动卡片早于 Qt 加载。`startup_splash.py` 在构建时把四种语言的短句编码为 Tcl 转义文本。用 `python verify_startup_animation.py` 检查实际画布、文字边界、阶段通信和无效语言回退。用 `python verify_package.py` 确认启动脚本、界面及译文随单文件 EXE 构建。

### 启动计时

先执行普通开发构建并静态核对单文件。用同一台机器、相同渲染方式和权限，在改动前后各运行三次，比较中位数。仅运行支持只读启动探测的本机开发包。

```powershell
.\BuildQt.ps1
.\.venv-qt\Scripts\python.exe verify_package.py
.\.venv-qt\Scripts\python.exe benchmark_startup.py --offscreen --check-tls
```

默认使用项目根目录的 `ClearSweep.exe`，可在脚本名后加路径和本批名称。脚本在 `startup-verification` 或 `--output` 指定目录下为每组创建独立的首选项、用户数据、QML 缓存和临时目录。使用只读清单并核对账户、普通权限和宿主响应，不写入安装时间和图标缓存。

外部时钟从发起进程前开始。报告中的 `hostStartedMs` 是到外层入口的时间，`pythonStartedMs` 还包括准备文件和解包，`firstFrameMs` 和 `inventoryReadyMs` 均为累计值。界面从外层入口计时。移除 `--offscreen` 并确认没有继承离屏环境变量可另测真实启动卡片和显示器。根据 `--check-tls` 检查本地 TLS 后端可用性，不访问 GitHub。无需另发计时版 EXE。

[F019](FEATURE_MATRIX.md#f019) 严格验收用 `benchmark_startup.py --offscreen --compatibility`，该参数包含 TLS 后端检查。三次启动都要取得外层入口计时、普通权限、桌面账户核对、单文件宿主、Qt 平台与完整只读清单。随后运行内置帮助和带随机查询词的 JSON 零匹配导出，复核文件摘要。缺失、格式不符或中途换包都不会生成通过报告。

只分享 `compatibility.json`。它保留 Windows 构建号、架构、EXE 摘要、计时中位数和检查结果。原始 `summary.json` 含本机目录。自动检查始终将真实授权与人工视觉验收标为未做。普通权限启动不等于已测标准用户与另一管理员账户的组合。

构建输出、测试截图、日志、本机软件清单和开发虚拟环境不提交。`.gitignore` 使用源码白名单。新增需要发布的源码或文档时同步更新发布清单。

## 发布

开发源码、[使用说明](USER_GUIDE.md)、[更新日志](../CHANGELOG.md)和 [ClearSweep Releases](https://github.com/AirYang-1/ClearSweep/releases) 都在 `AirYang-1/ClearSweep` 维护。开发检出使用 `https://github.com/AirYang-1/ClearSweep.git` 作为 `origin`，主分支跟踪 `origin/main`。当前及历史自有源码按 [GPL-3.0-only](../LICENSE) 授权，对应源码入口见 [源码与反馈](../README.md#源码与反馈)。

### 源码推送与下载版节奏

- 本地按独立改动提交。完成一批可独立使用、测试通过的功能，就把相关源码和文档一起推送。互相依赖的小功能合成同一批。
- 每次推送同步更新[更新日志](../CHANGELOG.md)和[使用说明](USER_GUIDE.md)。对照[功能编号](FEATURE_MATRIX.md)记录交付范围，在[路线图](ROADMAP.md)只划掉已验收的部分，标注「本机已验证」。发布后再补实际版本。
- 公开单文件 EXE 按能独立交付的里程碑发布。功能开发期间以约 2–4 周为参考，并以本机验收和用户试用确认作为发布时间依据。重大回归或安全修复可单独发补丁。正式下载和自动更新以 GitHub Releases 为准。日常开发包沿用三段数字并单独显示 DEV，校验时以对应 Release 的文件为准。

### 功能和质量记录维护

1. 沿用 F 编号追踪功能，使用 A 编号记录问题。合并开发时保留各项验收条件及相互链接，跨阶段工作仅更新实际完成的范围。
2. 针对新增、修改和受影响的入口验证。区分模拟、隔离测试和真实系统结果。在[质量记录](QUALITY.md)中写明状态、日期、修复提交和验证范围，未覆盖的环境继续标注。只改说明时按文档核对记录。
3. 文档变更检查相对链接、页内锚点、编号和适用版本。新增文件需列入 `tools/prepare_publication.py` 的 `PUBLIC_FILES`，与 Git 跟踪文件保持一致。纯文档批次无需重建 EXE 或刷新正式校验文件。
4. 发布时核对功能表、质量记录与 Release 标签。仅将已随该版本交付的条目标为「已发布」，保留待验证项目和已知限制。

### 正式版发布

1. 更新 `app_meta.py`、更新日志和第三方声明，提交准备发布的源码。确认已跟踪文件没有未提交修改，再运行 `.\BuildQt.ps1 -ReleaseBuild` 与 `python verify_package.py --release`。默认构建用于开发，不能直接作为正式发布包。
2. 运行 `python tools/prepare_publication.py` 生成校验文件及第三方声明。审阅并提交计划中的文件，再将 `main` 推送到公开仓库。 若正式启用了签名流程，使用清单原始字节生成分离 CMS，放在同目录的 `SHA256SUMS.txt.p7s`，再运行准备检查。出现附件但内容无效、签名者未获授权或文件变化时停止发布。
3. 配置指向 `https://github.com/AirYang-1/ClearSweep.git` 的 Git 远端后，使用已授权的 GitHub CLI 运行 `python tools/publish_github.py`。脚本检查当前提交、公开仓库和版本标签，发布 `ClearSweep.exe`、`SHA256SUMS.txt`、`ThirdPartyNotices.txt` 和 `LICENSE`。有已核实的独立签名时加发 `SHA256SUMS.txt.p7s`。在发布说明链接到该版本的源码归档。发布后匿名校验 EXE 的 SHA-256。
