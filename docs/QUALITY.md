# ClearSweep 质量记录

[开发路线图](ROADMAP.md) · [功能对照表](FEATURE_MATRIX.md) · [使用说明](USER_GUIDE.md) · [更新日志](../CHANGELOG.md)

**更新于 2026-12-21** · 初次审查对照 [v2.2.0](https://github.com/AirYang-1/ClearSweep/releases/tag/v2.2.0) 与 [主分支 89592cd](https://github.com/AirYang-1/ClearSweep/commit/89592cd7c7c740d063177f307cf92d4a41a7e3d4)。共 22 条审查项。主分支已有 5 项本机验证通过，13 项待修复、1 项待实机核验、2 项文档已核对、1 项待决定。没有发布新 EXE。

**当前使用建议**　操作前核对软件、账户和完整路径。遇到共用目录、归属不明或未完成的扫描，先取消操作，刷新后再审阅。重要文件请另留副本。恢复方式见[操作历史与恢复中心](USER_GUIDE.md#操作历史与恢复中心)。

[S1 操作保护](#s1) · [S2 可靠性](#s2) · [S3 界面与说明](#s3) · [验证范围](#验证范围)

## 记录方式

- 每条审查项沿用固定的 A 编号。相关 F 编号链接到功能对照表。同一条修复可以覆盖多个入口，按受影响范围验收。
- 「隔离验证」和「模拟」表示已核对相应条件。「源码核对」表示根据调用关系发现需要检查的范围，未据此断言发生了真实系统操作。
- 处理中标为「开发中」。修复并通过相关测试后标为「本机已验证」，补充验证日期、提交及结果。正式发布后填入版本和 Release 链接。仅说明调整标为「文档已核对」。
- 公开记录保留影响范围、状态和验收条件。未修复的高影响问题不附详细触发步骤、个人数据或原始测试日志。

<a name="s1"></a>

## S1 · P1 操作保护（6 项）

发布前优先处理。A01 至 A05 本机已验证。A06 的本机同账户与隔离验证已通过，仍需真实跨账户测试。

| 编号与主题 | 状态 | 核对依据 | 验收条件 | 相关功能 | 修复版本 |
| --- | --- | --- | --- | --- | --- |
| <a name="a01"></a>A01 · ~~残留目录保护~~ | 本机已验证 | 已知目录与重定向模拟 | 各入口统一识别系统与个人目录，受保护范围不可提交。 | [F005](FEATURE_MATRIX.md#f005) [F026](FEATURE_MATRIX.md#f026) [F038](FEATURE_MATRIX.md#f038) [F065](FEATURE_MATRIX.md#f065) [F066](FEATURE_MATRIX.md#f066) [F100](FEATURE_MATRIX.md#f100) | [691fb1a](https://github.com/AirYang-1/ClearSweep/commit/691fb1a1b55b6cfa646e06876183b67cc853eea1) · 未发布 |
| <a name="a02"></a>A02 · ~~回收目标复核~~ | 本机已验证 | 临时目录与 Windows 回收站 | 提交时核对审阅记录。目标或规则变化时停止，未变化的目录可另行确认。 | [F005](FEATURE_MATRIX.md#f005) [F026](FEATURE_MATRIX.md#f026) [F038](FEATURE_MATRIX.md#f038) [F052](FEATURE_MATRIX.md#f052) [F059](FEATURE_MATRIX.md#f059) [F100](FEATURE_MATRIX.md#f100) | [01cf9be](https://github.com/AirYang-1/ClearSweep/commit/01cf9be7a11e92a4d5519c473294eda97560e6c3) · 未发布 |
| <a name="a03"></a>A03 · ~~历史目录归属~~ | 本机已验证 | 临时历史与模拟清单 | 所有入口使用同一归属判断，存在歧义时只供查看。 | [F005](FEATURE_MATRIX.md#f005) [F026](FEATURE_MATRIX.md#f026) [F100](FEATURE_MATRIX.md#f100) | [691fb1a](https://github.com/AirYang-1/ClearSweep/commit/691fb1a1b55b6cfa646e06876183b67cc853eea1) · 未发布 |
| <a name="a04"></a>A04 · ~~批量审阅的范围与计量~~ | 本机已验证 | Qt 界面、临时目录与 Windows 回收站 | 核对关联软件，按实际处理范围计数和统计体积，回执可追溯。 | [F005](FEATURE_MATRIX.md#f005) [F006](FEATURE_MATRIX.md#f006) [F038](FEATURE_MATRIX.md#f038) [F100](FEATURE_MATRIX.md#f100) | [89f4432](https://github.com/AirYang-1/ClearSweep/commit/89f4432d7066e4c61c17c4e85b6407894da49e5a) · 未发布 |
| <a name="a05"></a>A05 · ~~桌面软件卸载确认~~ | 本机已验证 | Qt 确认、Windows 临时登记与测试卸载器 | 单项、列表和队列遵循一致的身份核对要求，目标不明确时停止。 | [F002](FEATURE_MATRIX.md#f002) [F006](FEATURE_MATRIX.md#f006) [F022](FEATURE_MATRIX.md#f022) [F025](FEATURE_MATRIX.md#f025) [F087](FEATURE_MATRIX.md#f087) | [b59b0a4](https://github.com/AirYang-1/ClearSweep/commit/b59b0a41382bf45cfbaf140c5de9fefcaf67e845) · 未发布 |
| <a name="a06"></a>A06 · 操作账户与权限范围 | 待实机核验 | Windows 11 同账户、临时登记和模拟失配 | ~~启动及提交核对、启动项备份账户校验~~。仍需在 Windows 10 和 11 上核对不同登录及提权场景。无法确认账户时不允许更改用户数据。 | [F007](FEATURE_MATRIX.md#f007) [F010](FEATURE_MATRIX.md#f010) [F039](FEATURE_MATRIX.md#f039) [F052](FEATURE_MATRIX.md#f052) [F072](FEATURE_MATRIX.md#f072) [F089](FEATURE_MATRIX.md#f089) [F101](FEATURE_MATRIX.md#f101) | [1608975](https://github.com/AirYang-1/ClearSweep/commit/16089750b5413184f870dd2eeeac9b3b4e7aecdd) · 未发布 |

**2026-12-20 · A01、A03 本机验证。** Windows 11 x64 通过 46 项目录与历史检查、26 项排除规则与模拟回调检查、18 个相关 Python 测试。单文件开发包已通过载荷、界面资源和权限清单校验。

- A01 核对了已知文件夹、模拟重定向、父级保护、启动目录、独立备份的原路径校验及专用子目录。另核对下载文件、安装包、重复文件和空目录的审阅入口。
- A03 使用临时历史和模拟清单覆盖唯一归属、历史冲突、路径别名、重复编号、重装、过期、清单不完整和旧勾选。冲突项在诊断列表保留原因，英日文提示保留原软件名。
- A01、A03 验证期间未更改系统已知文件夹设置，未执行真实卸载或回收。

**2026-12-20 · A02 本机验证。** Windows 11 x64 通过 20 项目标复核、7 项回收站检查和 19 个相关 Python 测试。受影响的目录与历史检查 46 项、排除规则与回调检查 26 项也已通过。单文件开发包已核对引擎、界面资源和管理员权限清单。

- 已复现并修复同名目录替换、同体积改写后恢复修改时间、新增空目录仍可沿用旧勾选的问题。另核对重命名、删除子项、文件写入中、变更排除规则、切换软件和取消扫描。预检失败时不开始备份或回收，未变化的目录可单独重新确认。
- 验证了批量勾选交接、独立备份前拦截、部分失败后的回执处理、缓存规则变化与模型文件复核。模型使用测试文件。真实 Windows 回收仅处理自建目录，已从回收站读回测试内容，锁定文件保留原位。
- 复核依据为卷、文件标识、相对路径、大小、属性和时间等元数据。常规扫描不逐字节校验内容。Windows 回收前会再次核对，最后一次核对和系统移动之间仍有时间间隔。重叠目录计量和关联记录见 [A04](#a04)。

**2026-12-20 · A04 本机验证。** Windows 11 x64 通过 23 项引擎检查和 26 个相关 Python 测试。单文件开发包已核对引擎、界面资源、脚本和权限清单。

- 同一目录、大小写与分隔符变体、父子目录、名称前缀相同的相邻目录、不同盘符分别验证。父子目录都选中时，原来重复计为 2.0 MB 的 1.0 MB 测试目录现只计一次。单独处理子目录后，父目录保留并要求重扫。
- 真实 Windows 回收只使用自建目录。父子目录同时勾选得到一个根目录、一张回收凭据，两个模拟软件组关联同一操作编号，并从回收站读回原始 17 字节。部分失败、过期子目录、关联备份的筛选与报告隐私使用隔离数据验证。没有卸载真实软件。
- Qt 离屏测试覆盖批量审阅、共享路径、确认与取消、关联回执和恢复入口。核对四种语言切换，检查 840 至 1280 像素宽的界面截图和控件布局。软件渲染模式跳过不支持的圆角遮罩，已验证主窗口可见。此轮未在硬件加速模式实测圆角。
- 关联范围以当次扫描已取得的目录证据为准。旧记录不能反推当时未保存的关联。其他清理入口的统一记录仍由 [A10](#a10) 跟踪。

**2026-12-21 · A05 本机验证。** Windows 11 x64 通过 31 个定向测试，单文件开发包的引擎、脚本、界面资源和权限清单校验通过。

- 列表行和详情分别覆盖 16 种清单变化。确认后不再提交旧目标。清单未刷新时，另用当前用户的临时卸载登记验证命令改变、同键更换软件、登记消失，两个入口均未运行旧命令。登记内容恢复但修订号变化也会拦截。
- 列表行、详情和救援分别连续确认两次，各产生一项任务和一条记录。测试卸载器返回取消，未启动清理。另测自建软件的子进程完成、队列逐项核对、重复登记、读取受限和中途暂停。
- Qt 离屏点击覆盖简中、繁中、英文、日文，缩放 100% 和 150%。窗口宽度 840 至 1280 像素，840 为测试强制缩窄。核对同名行、确认、取消、登记变化提示及收起详情后恢复列显示。MSI、商店和占用重试界面使用模拟数据。
- 未卸载第三方软件。复核范围是卸载登记和命令，未校验卸载文件的完整内容。最终读取登记与 Windows 创建进程之间仍有时间间隔。账户一致性见 [A06](#a06)。

**2026-12-21 · A06 部分验证。** Windows 11 x64 同一账户的非提权开发会话，20 项原生账户与启动项检查、26 项排除规则和回收回调检查、44 个相关 Python 测试通过。单文件开发包的脚本、引擎、界面资源及管理员权限清单通过静态校验。

- 实际桌面账户与引擎返回的 SID 一致。用临时注册表位置和快捷方式样本核对禁用、恢复、原始命令和类型。核对失败时不运行任务、不新建历史；保存中途失去确认时原文件保持不变。额外使用自建卸载器验证取消行为。
- 模拟不同账户、系统服务、桌面暂不可用和确认后身份变化。Qt 四语界面在 100% 与 150% 缩放下核对关闭、重试、启动管理、设置及卸载确认。商店页面的确认、取消、不可卸载项及结果提示使用模拟数据。没有卸载第三方软件或更改真实启动项。
- **待实机核验**。Windows 10、Windows 11 分别核对管理员本人提权、标准用户输入另一管理员凭据及桌面身份不可用。尚未实际切换用户或验证这些 UAC 场景。按操作提权仍属 [F072](FEATURE_MATRIX.md#f072)。恢复前的完整性和冲突预检继续由 [A11](#a11) 跟踪。

<a name="s2"></a>

## S2 · P2 可靠性与数据准确性（11 项）

优先处理扫描状态、卸载结果、历史和恢复。互相影响的改动可与 S1 一起开发，分别记录验收。

| 编号与主题 | 状态 | 核对依据 | 验收条件 | 相关功能 | 修复版本 |
| --- | --- | --- | --- | --- | --- |
| <a name="a07"></a>A07 · 刷新、取消和部分结果 | 待修复 | 模拟时序 | 未完整核验的结果只能查看。重新扫描后仅允许操作当前范围。 | [F005](FEATURE_MATRIX.md#f005) [F026](FEATURE_MATRIX.md#f026) [F065](FEATURE_MATRIX.md#f065) [F100](FEATURE_MATRIX.md#f100) | — |
| <a name="a08"></a>A08 · MSI 卸载后的残留判断 | 待修复 | 隔离验证 | 按产品及安装范围核对移除状态，允许复核已卸载产品的专属目录。 | [F005](FEATURE_MATRIX.md#f005) [F022](FEATURE_MATRIX.md#f022) [F024](FEATURE_MATRIX.md#f024) [F069](FEATURE_MATRIX.md#f069) | — |
| <a name="a09"></a>A09 · 历史报告和备份索引 | 待修复 | 临时记录 | 列表分页不影响同组报告完整性或既有备份检索。 | [F003](FEATURE_MATRIX.md#f003) [F004](FEATURE_MATRIX.md#f004) [F017](FEATURE_MATRIX.md#f017) [F038](FEATURE_MATRIX.md#f038) [F101](FEATURE_MATRIX.md#f101) | — |
| <a name="a10"></a>A10 · 各类操作的统一记录 | 待修复 | 源码核对 | 空间回收和专项登记变更能查到处理结果、失败原因及可用的备份引用。 | [F003](FEATURE_MATRIX.md#f003) [F004](FEATURE_MATRIX.md#f004) [F038](FEATURE_MATRIX.md#f038) [F042](FEATURE_MATRIX.md#f042) [F052](FEATURE_MATRIX.md#f052) [F054](FEATURE_MATRIX.md#f054) [F055](FEATURE_MATRIX.md#f055) [F056](FEATURE_MATRIX.md#f056) [F057](FEATURE_MATRIX.md#f057) [F100](FEATURE_MATRIX.md#f100) [F112](FEATURE_MATRIX.md#f112) | — |
| <a name="a11"></a>A11 · 恢复前的备份状态 | 待修复 | 隔离验证 | 区分完整、缺失、冲突与无法核验。有问题时说明原因，保留重新检查入口。 | [F004](FEATURE_MATRIX.md#f004) [F038](FEATURE_MATRIX.md#f038) [F039](FEATURE_MATRIX.md#f039) [F101](FEATURE_MATRIX.md#f101) | — |
| <a name="a12"></a>A12 · 进行中的操作和队列状态 | 待修复 | 模拟任务 | 关闭窗口、保存失败及重开时明确显示未完成任务，避免重复执行。 | [F003](FEATURE_MATRIX.md#f003) [F006](FEATURE_MATRIX.md#f006) [F022](FEATURE_MATRIX.md#f022) [F025](FEATURE_MATRIX.md#f025) | — |
| <a name="a13"></a>A13 · 软件身份与发现时间 | 待修复 | 模拟清单 | 区分新产品、原软件升级及首次入库，保留日期来源。 | [F001](FEATURE_MATRIX.md#f001) [F011](FEATURE_MATRIX.md#f011) [F012](FEATURE_MATRIX.md#f012) | — |
| <a name="a14"></a>A14 · 清单导出的日期和来源 | 待修复 | 模拟导出 | HTML 日期与依据一致，CSV 保留登记视图及原始时间字段。 | [F001](FEATURE_MATRIX.md#f001) [F011](FEATURE_MATRIX.md#f011) [F017](FEATURE_MATRIX.md#f017) | — |
| <a name="a15"></a>A15 · 同时打开多个窗口的偏好保存 | 待修复 | 临时配置 | 分别修改的设置都能保留，同一设置发生冲突时有明确规则。 | [F018](FEATURE_MATRIX.md#f018) [F070](FEATURE_MATRIX.md#f070) [F085](FEATURE_MATRIX.md#f085) [F114](FEATURE_MATRIX.md#f114) | — |
| <a name="a16"></a>A16 · 缓存统计覆盖范围 | 待修复 | 隔离验证 | 标明统计上限、未统计项目和中断原因，区分零占用与尚未测量。 | [F052](FEATURE_MATRIX.md#f052) [F065](FEATURE_MATRIX.md#f065) [F073](FEATURE_MATRIX.md#f073) [F074](FEATURE_MATRIX.md#f074) [F086](FEATURE_MATRIX.md#f086) [F095](FEATURE_MATRIX.md#f095) | — |
| <a name="a17"></a>A17 · 开发包与正式包的版本标识 | 待修复 | 版本核对 | 关于页标明渠道和构建标识。正式版比较、更新提示及官方文件校验保持正确。 | [F019](FEATURE_MATRIX.md#f019) [F063](FEATURE_MATRIX.md#f063) [F084](FEATURE_MATRIX.md#f084) | — |

<a name="s3"></a>

## S3 · P3 界面与使用说明（5 项）

文档修正可先合入。语言布局及快照行为继续单独跟踪，列表排序保留决策。

| 编号与主题 | 状态 | 核对依据 | 验收条件 | 相关功能 | 修复版本 |
| --- | --- | --- | --- | --- | --- |
| <a name="a18"></a>A18 · 磁盘快照中的文件名变化 | 待修复 | 隔离验证 | 遵循目录的大小写规则，区分改名、真实增减与不同文件。 | [F057](FEATURE_MATRIX.md#f057) [F058](FEATURE_MATRIX.md#f058) [F083](FEATURE_MATRIX.md#f083) | — |
| <a name="a19"></a>A19 · 空间管理的语言和布局 | 待修复 | 主分支界面 | 补齐英日文预览，核对四语在窄窗口、大字号与不同缩放下的按钮、状态及确认框。 | [F018](FEATURE_MATRIX.md#f018) [F052](FEATURE_MATRIX.md#f052) [F055](FEATURE_MATRIX.md#f055) [F056](FEATURE_MATRIX.md#f056) [F059](FEATURE_MATRIX.md#f059) [F085](FEATURE_MATRIX.md#f085) [F086](FEATURE_MATRIX.md#f086) [F094](FEATURE_MATRIX.md#f094) | — |
| <a name="a20"></a>A20 · ~~商店应用与队列的使用说明~~ | 文档已核对 | 文档核对 | 路线图与指南明确商店应用单独确认，结果进入操作历史，不加入桌面队列。 | [F006](FEATURE_MATRIX.md#f006) [F007](FEATURE_MATRIX.md#f007) | 仅文档 |
| <a name="a21"></a>A21 · ~~每项功能的交付状态和适用版本~~ | 文档已核对 | 文档核对 | 区分下载版和主分支，在功能表保留编号、入口及交付边界，拆分跨阶段验收。 | [F004](FEATURE_MATRIX.md#f004) [F008](FEATURE_MATRIX.md#f008) [F010](FEATURE_MATRIX.md#f010) [F015](FEATURE_MATRIX.md#f015) [F042](FEATURE_MATRIX.md#f042) [F052](FEATURE_MATRIX.md#f052) [F053](FEATURE_MATRIX.md#f053) [F070](FEATURE_MATRIX.md#f070) [F087](FEATURE_MATRIX.md#f087) [F089](FEATURE_MATRIX.md#f089) [F095](FEATURE_MATRIX.md#f095) [F101](FEATURE_MATRIX.md#f101) | 仅文档 |
| <a name="a22"></a>A22 · 软件列表的版本排序 | 待决定 | 需求核对 | 现有排序方式已在指南列明。若补充版本排序，需单独验收数字分段、缺失值和非标准版本。 | [F011](FEATURE_MATRIX.md#f011) [F012](FEATURE_MATRIX.md#f012) | — |

## 验证范围

| 范围 | 本次结果 |
| --- | --- |
| 定向测试 | 正式标签 45 项、主分支 76 项分别通过。两组有重叠，按版本单列。 |
| 界面验证 | 主分支操作历史与恢复、队列与残留、磁盘与快照三组流程通过。另记录空间管理的待适配项 A19。 |
| 更新与校验 | 两个版本的启动及手动更新查询均收到正常响应。正式 EXE 与对应发布校验值一致。 |
| 操作保护 | 用临时目录和模拟记录复核权限判断、内容校验和恢复冲突等条件。没有执行真实卸载或清理用户数据。 |
| 文档 | A20 已核对[桌面队列](USER_GUIDE.md#串行卸载队列)与[商店应用](USER_GUIDE.md#卸载当前账户的商店应用)的不同入口。A21 已补齐[功能范围](FEATURE_MATRIX.md)、[发布节奏](DEVELOPMENT.md#源码推送与下载版节奏)和指南中的适用版本。 |

本轮验证环境为 Windows 11 x64。项目已有测试通过与新增的边界问题可以同时成立。Windows 10、多账户提权及真实卸载器的完整行为仍需在相应环境复核。
