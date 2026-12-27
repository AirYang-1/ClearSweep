import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: finder
    objectName: "featureSearchDialog"
    signal routeSelected(var route)
    modal: true
    focus: true
    anchors.centerIn: parent
    width: Math.min(570, parent ? parent.width - 40 : 570)
    padding: 18

    readonly property var routes: [
        {title:"关键词查找", area:"残留审阅", aliases:"registry path file 検索 レジストリ", terms:"注册表 文件 路径 键名 专项扫描", mode:5},
        {title:"安装跟踪", area:"软件管理", aliases:"install tracking monitor file changes インストール追跡", terms:"安装前后 安装包 建立基线 登记变化", page:8},
        {title:"跟踪日志库", area:"软件管理", aliases:"session logs library merge import export 追跡ログ", terms:"跟踪日志 日志库 合并记录 日志导入 导出日志", page:8,library:true},
        {title:"操作历史", area:"操作与恢复", aliases:"uninstall log history report 履歴 レポート", terms:"卸载查询 卸载历史 记录 报告", page:5},
        {title:"恢复中心", area:"操作与恢复", aliases:"recover backup restore バックアップ 復元", terms:"备份 登记 注册表备份 回收站 找回", page:5, recovery:true},
        {title:"还原点", area:"恢复中心", aliases:"restore points system protection checkpoint 復元ポイント", terms:"系统恢复 系统保护 创建还原点", page:5, recovery:true, protection:true},
        {title:"备份文件", area:"操作与恢复", aliases:"backup files unlinked archive バックアップファイル", terms:"未关联备份 旧备份 查找备份", page:5, recovery:true, backupFiles:true},
        {title:"右键菜单", area:"系统工具 · 桌面集成", aliases:"shell explorer right click メニュー", terms:"外壳 菜单 资源管理器", mode:1},
        {title:"桌面右键入口", area:"系统工具 · 桌面集成", aliases:"desktop background menu context デスクトップ 右クリック", terms:"应用入口 桌面背景 右键命令 添加菜单",entry:"menu"},
        {title:"运行别名", area:"系统工具 · 桌面集成", aliases:"Win+R run alias Windows Terminal 実行 ターミナル", terms:"应用入口 运行框 别名 打开终端 命令",entry:"alias"},
        {title:"环境变量",area:"系统工具 · 配置诊断",aliases:"environment PATH duplicate folder 環境変数 重複",terms:"用户 PATH 系统 PATH 缺失目录 重复路径 变量展开 还原备份",configuration:"path"},
        {title:"修复指引",area:"系统工具 · 配置诊断",aliases:"repair troubleshoot guide Windows 診断 トラブルシューティング",terms:"系统修复 项目库 故障 自检 症状",configuration:"repair"},
        {title:"网络诊断",area:"系统工具 · 配置诊断",aliases:"network adapter interface gateway ethernet IP DHCP アダプター",terms:"网卡 适配器 网络设置 网关 网络连接",configuration:"network"},
        {title:"名称解析",area:"系统工具 · 网络诊断",aliases:"DNS domain delay echo ping lookup ICMP キャッシュ",terms:"域名 网络延迟 刷新 DNS 缓存",configuration:"lookup"},
        {title:"Hosts",area:"系统工具 · 网络诊断",aliases:"hosts mapping domain backup duplicate 重複",terms:"域名 映射 重复行 地址 备份",configuration:"hosts"},
        {title:"隐私策略",area:"系统工具 · 配置诊断",aliases:"privacy policy Windows Office Edge Chrome Firefox telemetry AllowTelemetry LetAppsAccess SearchSuggestEnabled プライバシーポリシー",terms:"遥测 联网体验 组织策略 隐私选项 应用权限 用户策略",configuration:"policy"},
        {title:"发送到与扩展", area:"系统工具 · 桌面集成", aliases:"send to sendto shell extensions handlers CLSID 送る 拡張", terms:"发送到 右键命令 外壳扩展 关联备份 来源与备份", mode:7},
        {title:"驱动包", area:"系统工具", aliases:"driver backup pnputil rollback oem inf ドライバ", terms:"驱动设备 驱动备份 核对备份 恢复驱动 同类旧版 设备管理器", mode:3},
        {title:"软件清单", area:"软件管理", aliases:"installed apps list favorites group columns export ソフト 一覧 お気に入り", terms:"已安装 应用 查软件 跨分类 搜软件 路径 收藏 快捷卸载 导出 视图 分组 显示列 隐藏软件", page:0},
        {title:"软件来源",area:"软件管理",aliases:"software catalog official sources vendor pages ソフトウェア 公式",terms:"软件库 官网 下载目录 官方来源",sources:"library"},
        {title:"创建与编辑",area:"启动管理",aliases:"create startup shortcut login app 起動 自動スタート",terms:"添加启动项 新建登录启动 修改快捷方式备注",entry:"startup"},
        {title:"装机清单",area:"软件管理 · 软件来源",aliases:"setup list new PC installation plan package download セットアップ",terms:"装机列表 新机 导入导出清单 分批装机 安装包下载 核对安装包",sources:"setup"},
        {title:"打开方式",area:"软件管理 · 软件来源",aliases:"openwith file association extension default handler 関連付け",terms:"扩展名 文件关联 默认程序 推荐应用",sources:"opener"},
        {title:"低频使用", area:"软件管理", aliases:"low use usage observation inactive usagehistory 使用頻度 観測", terms:"本机使用观察 活跃天数 前台样本 使用情况 低频使用 观察设置", usage:true},
        {title:"命令行用法", area:"软件管理", aliases:"CLI powershell command line --list json csv html コマンドライン", terms:"命令行只读清单 导出", cli:true},
        {title:"卸载队列", area:"软件管理", aliases:"uninstall batch remove queue アンインストール 一括 QuietUninstallString preflight", terms:"多选 批量 串行 软件卸载 检查队列 高级选项 静默声明 每次一项", queue:true},
        {title:"卸载救援", area:"软件管理", aliases:"uninstall rescue path locate shortcut exe drop window picker ウィンドウ ドロップ アンインストール 救済", terms:"定位软件 安装路径 EXE 快捷方式 拖入 定位窗口 拖到窗口 取点 粘贴定位", page:6},
        {title:"MSI 诊断", area:"软件管理 · 卸载救援", aliases:"repair modify 修復 変更", terms:"组件 Windows Installer 修复 修改 产品代码", msi:true},
        {title:"厂商工具", area:"软件管理 · 卸载救援", aliases:"vendor tools official cleaner Office Zoom Adobe AMD Docker Visual Studio Java .NET メーカー 公式", terms:"厂商清除器 厂商工具 官方卸载指南 卸载疑难解答", guides:true},
        {title:"占用与重试", area:"操作与恢复", aliases:"process locks retry プロセス", terms:"文件占用 进程 关闭 重启 卸载失败", locks:true},
        {title:"按软件审阅", area:"残留审阅", aliases:"leftover scan 残留 スキャン", terms:"指定目录 卸载残留 关联登记", page:1, related:true},
        {title:"历史残留", area:"残留审阅", aliases:"old remnants 履歴 残留", terms:"旧残留 历史目录", mode:0},
        {title:"失效登记", area:"残留审阅", aliases:"registry reference レジストリ DefaultIcon OpenWith", terms:"App Paths 孤立登记 失效引用 应用图标登记 打开方式登记", mode:6},
        {title:"磁盘占用", area:"空间管理", aliases:"storage snapshot size ディスク 容量", terms:"分析 目录大小 空间 快照历史 体积增长 保存快照", page:4, section:0},
        {title:"应用缓存", area:"空间管理", aliases:"cache browser ai logs ブラウザ キャッシュ", terms:"缓存 清理规则 浏览器 配置档 社交 AI 日志 旧运行时", page:4, section:1},
        {title:"隐私审阅", area:"空间管理", aliases:"privacy browser profiles Edge プライバシー", terms:"浏览器配置档 浏览器缓存", privacy:"edge",kind:"cache"},
        {title:"浏览历史", area:"空间管理 · 隐私审阅", aliases:"history Chrome browsing data 閲覧履歴", terms:"浏览历史 上网记录",privacy:"chrome",kind:"history"},
        {title:"会话恢复", area:"空间管理 · 隐私审阅", aliases:"Firefox session restore ブラウザ セッション", terms:"会话标签页",privacy:"firefox",kind:"session"},
        {title:"登录与站点", area:"空间管理 · 隐私审阅", aliases:"Brave Cookie login ログイン情報", terms:"登录数据 站点数据 密码",privacy:"brave",kind:"signin"},
        {title:"Office 最近记录", area:"空间管理 · 隐私审阅", aliases:"Microsoft Word Excel PowerPoint File MRU", terms:"最近使用文档",privacy:"office",kind:"recent"},
        {title:"Windows 最近记录", area:"空间管理 · 隐私审阅", aliases:"Recent Jump List Explorer ジャンプリスト", terms:"最近使用文件 跳转列表",privacy:"windows",kind:"recent"},
        {title:"临时文件", area:"空间管理", aliases:"temp cleanup junk 一時 ごみ", terms:"清理规则 垃圾 安装包 着色器 缩略图", page:4, section:2},
        {title:"系统存储", area:"空间管理", aliases:"system storage windows cache システム記憶域", terms:"更新缓存 临时目录 磁盘清理", storageKind:"download"},
        {title:"传递优化缓存", area:"空间管理 · 系统存储", aliases:"delivery optimization DoSvc 配信の最適化", terms:"传递优化", storageKind:"delivery"},
        {title:"以前的 Windows 安装", area:"空间管理 · 系统存储", aliases:"Windows.old previous rollback 以前のバージョン", terms:"回退 旧系统 升级遗留", storageKind:"previous"},
        {title:"报告与日志", area:"空间管理 · 系统存储", aliases:"WER CBS DISM error reports ログ", terms:"诊断 系统日志 错误报告", storageKind:"wer-queue"},
        {title:"崩溃转储", area:"空间管理 · 系统存储", aliases:"memory.dmp minidump CrashDumps ダンプ", terms:"系统内存转储 应用崩溃", storageKind:"crashes"},
        {title:"字体服务缓存", area:"空间管理 · 系统存储", aliases:"FontCache fntcache.dat フォント", terms:"字体缓存", storageKind:"font"},
        {title:"遗留安装包", area:"空间管理", aliases:"installers packages インストーラー", terms:"下载 文件 安装程序 MSI EXE MSIX APPX", page:4, section:5},
        {title:"下载文件", area:"空间管理", aliases:"downloads ダウンロード", terms:"下载目录 修改时间 压缩包 文档 音视频 图片", page:4, section:8},
        {title:"文件整理", area:"空间管理", aliases:"shortcuts empty folders 空 フォルダー", terms:"失效快捷方式 .lnk 空文件夹 空目录 缺失目标", page:4, section:6},
        {title:"重复文件", area:"空间管理 · 文件整理", aliases:"duplicates 重複", terms:"查重 同内容 硬链接 副本 SHA-256", page:4, section:7},
        {title:"回收站与剪贴板", area:"空间管理", aliases:"recycle bin clipboard クリップボード", terms:"回收站占用 逐盘 清空 剪贴板 清除 释放", page:4, section:4},
        {title:"AI 模型", area:"空间管理", aliases:"local models family shards LoRA Embedding ComfyUI Hugging Face Ollama モデル 分割 共有", terms:"模型容量 本地模型 模型族详情 共享文件 分片", page:4, section:3},
        {title:"启动项", area:"启动管理", aliases:"startup autorun startup status startup apps 自動起動 起動設定", terms:"开机 自启动 Run Startup 启动状态 已启用 已注册 Windows 启动应用 任务管理器", page:2},
        {title:"已禁用备份", area:"启动管理", aliases:"disabled startup restore 無効", terms:"恢复启动项 自启备份", page:2, backups:true},
        {title:"来源与归属", area:"启动管理", aliases:"RunOnce logon tasks owners ログオン", terms:"一次性启动 登录任务 启动来源 归属软件 运行账户", page:2, origins:true},
        {title:"服务与计划任务", area:"启动管理", aliases:"services schedule taskschd.msc services.msc dependencies サービス タスク", terms:"服务 计划任务 运行状态 依赖关系 触发器 任务条件", services:true},
        {title:"此电脑图标", area:"系统工具 · 桌面集成", aliases:"explorer icons アイコン", terms:"失效图标 资源管理器", mode:2},
        {title:"Windows 工具", area:"系统工具", aliases:"windows tools", terms:"维护工具 工具收藏", mode:4},
        {title:"Windows 组件", area:"系统工具 · 系统检查", aliases:"packages provisioned preinstalled system components Appx MSIX dependencies パッケージ 依存", terms:"系统组件 预装应用 整机精简 系统签名 新用户 框架 共享 依赖", check:"components"},
        {title:"更新与防护", area:"系统工具 · 系统检查", aliases:"wua kb patches update history security Defender antivirus policy Windows Update 更新プログラム セキュリティ", terms:"补丁 更新历史 卸载更新 防护 安全中心 策略 防病毒", check:"updates"},
        {title:"系统空间与行为", area:"系统工具 · 系统检查", aliases:"hiberfil.sys pagefile.sys swapfile.sys hibernation fast startup Windows options effects OneDrive game DVR long paths 休止状態 高速スタートアップ", terms:"休眠文件 快速启动 系统盘 分页文件 交换文件 系统动画 游戏录制 长路径 同步", check:"options"},
        {title:"应用权限与通知", area:"系统工具 · 系统检查", aliases:"appprivacy permissions background camera microphone location notifications appx webcam アクセス許可 通知 バックグラウンド", terms:"软件权限 摄像头 麦克风 位置 通知 联系人 日历 后台活动 应用休眠 文件系统访问", check:"permissions"},
        {title:"常规设置", area:"设置", aliases:"language languages english japanese chinese shortcuts lang 日本語 英語 中国語 言語 言语 英文 日文 日语 語言 语言", terms:"语言 列表密度 快捷键", settings:"general"},
        {title:"外观", area:"设置", aliases:"themes colors glow motion animation font opacity テーマ 光 色 フォント", terms:"主题 光效 透明度 动效 字体", settings:"appearance"},
        {title:"主题壁纸", area:"设置 · 外观", aliases:"wallpaper background image 壁紙 背景", terms:"共用壁纸 独立壁纸 仅此主题 背景图片 填充 完整显示 强度 墙纸", settings:"appearance", wallpaper:true},
        {title:"扫描规则", area:"设置", aliases:"exclusions ignore rules 除外 ルール", terms:"排除项 路径保护 忽略 登记 导入规则 导出规则 配置", settings:"scan"},
        {title:"扫描提醒", area:"设置 · 扫描规则", aliases:"scan reminder schedule weekly daily リマインダー", terms:"定时 扫描时间 周期 提醒时间",settings:"reminders"},
        {title:"扫描报告", area:"空间管理", aliases:"scan report read only csv スキャンレポート", terms:"维护计划 只读报告 扫描队列",page:4,section:11},
        {title:"磁盘活动",area:"空间管理",aliases:"disk activity folder watch I/O ディスク アクティビティ",terms:"文件变化 目录观察 实时速率 当前占用 重命名",page:4,section:12},
        {title:"数据与备份", area:"设置", aliases:"preferences backup settings import export configuration migration 設定 移行 バックアップ", terms:"备份目录 用户数据 配置导入导出 导入配置 导出配置 预览导入 配置迁移 列与分组显示 分组与收藏 扫描排除规则 JSON", settings:"data"},
        {title:"便携配置", area:"设置 · 数据与备份", aliases:"portable profile removable preferences USB ポータブル", terms:"便携数据 数据位置 移动盘 偏好 程序旁 恢复上一份", settings:"portable"},
        {title:"系统集成", area:"设置", terms:"系统集成 权限 管理员", aliases:"integration explorer permissions admin 権限", settings:"integration"},
        {title:"账户与权限", area:"设置 · 系统集成", terms:"核对账户 测试管理员授权 登录 桌面 提权", aliases:"UAC account check consent 管理者 照合", settings:"integration", accountCheck:true},
        {title:"资源管理器右键入口", area:"设置 · 系统集成", terms:"启用右键定位 撤回右键定位 菜单 定位软件 快捷方式 目录", aliases:"explorer locate context menu エクスプローラー 右クリック", settings:"integration"},
        {title:"更新与关于", area:"设置", aliases:"updates about verify version startup diagnostics exe SHA256 signature Authenticode 署名 更新 バージョン", terms:"检查更新 下载版本 EXE 校验 启动诊断 哈希 发布者 独立发布签名", settings:"about"},
        {title:"本机诊断报告", area:"设置 · 更新与关于", aliases:"hardware diagnostic report CPU RAM GPU SSD HDD disks ハードウェア 診断レポート", terms:"硬件盘点 设备摘要 启动耗时 权限 磁盘与卷 操作统计 预览 导出", settings:"about", report:true}
    ].concat(backend.windowsTools.catalog.map(t => ({title:t.title, area:"系统工具 · Windows 工具",
        aliases:t.destination + " " + t.keywords, terms:t.hint, tool:t.index}))).concat(backend.configuration.guideRoutes)

    function areaLabel(area, language) {
        return area.split(" · ").map(part => appearance.localized(part, language)).join(" · ")
    }

    // Index the original and translated names once. Users can switch back even
    // when the active interface language is unfamiliar.
    readonly property var searchIndex: routes.map(route => {
        const source = [route.title, route.area, route.terms].join(" ")
        return [source, appearance.localized(source, "zh-TW"), route.aliases,
                appearance.localized(route.title, "en-US"), areaLabel(route.area, "en-US"),
                appearance.localized(route.title, "ja-JP"), areaLabel(route.area, "ja-JP")].join(" ").toLowerCase()
    })

    readonly property var results: {
        const terms = searchField.text.trim().toLowerCase().split(/\s+/).filter(Boolean)
        if (!terms.length) return routes.slice(0,5)
        return routes.filter((route, index) => {
            const label = searchIndex[index]
            return terms.every(term => label.includes(term))
        })
    }

    function openSearch() {
        searchField.clear()
        open()
        searchField.forceActiveFocus()
        resultList.currentIndex = 0
    }

    function choose(index) {
        if (index < 0 || index >= results.length) return
        const route = results[index]
        close()
        routeSelected(route)
    }

    Overlay.modal: Rectangle { color: "#99060609" }

    contentItem: ColumnLayout {
        spacing: 10
        Text {
            text: appearance.localized("找功能", appearance.language)
            color: appearance.palette.text
            font.pixelSize: Math.round(18 * appearance.fontScale)
            font.weight: Font.DemiBold
        }
        TextField {
            id: searchField
            objectName: "featureSearchField"
            Layout.fillWidth: true
            implicitHeight: 40
            placeholderText: appearance.localized("输入功能名称，例如卸载查询、右键菜单或备份", appearance.language)
            color: appearance.palette.text
            placeholderTextColor: appearance.palette.muted
            selectByMouse: true
            onTextChanged: resultList.currentIndex = finder.results.length ? 0 : -1
            onAccepted: finder.choose(resultList.currentIndex)
            Keys.onDownPressed: if (resultList.currentIndex < finder.results.length - 1) resultList.incrementCurrentIndex()
            Keys.onUpPressed: if (resultList.currentIndex > 0) resultList.decrementCurrentIndex()
            background: Rectangle {
                radius: 9
                color: Qt.alpha(appearance.palette.overlay, 0.078)
                border.color: searchField.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.208)
            }
        }
        ListView {
            id: resultList
            objectName: "featureSearchResults"
            Layout.fillWidth: true
            Layout.preferredHeight: 248
            clip: true
            model: finder.results
            spacing: 3
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: resultButton
                required property var modelData
                required property int index
                objectName: "featureResult" + index
                width: ListView.view.width
                height: labelLayout.implicitHeight + 14
                highlighted: ListView.isCurrentItem
                Accessible.name: resultTitle.text + " · " + resultArea.text
                leftPadding: 18
                background: Item {
                    Rectangle {
                        anchors.fill: parent
                        anchors.leftMargin: 9
                        radius: 8
                        color: !resultButton.highlighted && resultButton.hovered ? Qt.alpha(appearance.palette.overlay,.07) : "transparent"
                    }
                    SelectionRow { anchors.fill: parent; cornerRadius: 8; visible: resultButton.highlighted }
                }
                contentItem: ColumnLayout {
                    id: labelLayout
                    spacing: 2
                    Text {
                        id: resultTitle
                        text: appearance.localized(resultButton.modelData.title, appearance.language)
                        color: appearance.palette.text
                        font.pixelSize: Math.round(14 * appearance.fontScale)
                    }
                    Text {
                        id: resultArea
                        text: finder.areaLabel(resultButton.modelData.area, appearance.language)
                        color: appearance.palette.muted
                        font.pixelSize: Math.round(11 * appearance.fontScale)
                    }
                }
                onClicked: finder.choose(index)
            }
            Text {
                anchors.centerIn: parent
                visible: resultList.count === 0
                text: appearance.localized("没有找到匹配的功能", appearance.language)
                color: appearance.palette.muted
                font.pixelSize: Math.round(13 * appearance.fontScale)
            }
        }
        Text {
            text: appearance.localized("↑ ↓ 选择  ·  Enter 前往  ·  Esc 关闭", appearance.language)
            color: appearance.palette.muted
            font.pixelSize: Math.round(11 * appearance.fontScale)
        }
    }
}
