import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    signal familyRequested(int index, string path)
    readonly property bool installerMode: backend.spaceSection === 5
    readonly property bool organizerMode: backend.spaceSection === 6
    readonly property bool duplicateMode: backend.spaceSection === 7
    readonly property bool downloadMode: backend.spaceSection === 8
    readonly property bool folderReviewMode: installerMode || organizerMode || duplicateMode || downloadMode
    readonly property bool rulesMode: backend.spaceSection === 1 || backend.spaceSection === 2
    readonly property bool modelsMode: backend.spaceSection === 3
    readonly property var totals: backend.cacheRuleStats.total
    readonly property bool narrow: width < 800 * appearance.fontScale
    function label(key) { return appearance.localized(key, appearance.language) }
    function message(text) { return appearance.localizedSpace(text || "", appearance.language) }
    function appLabel(name) {
        if (name.startsWith("微信" + " · ")) return label("微信") + name.slice(2)
        return ["微信", "用户临时文件", "DirectX 着色器", "缩略图", "Windows 更新缓存",
                "Windows 临时目录", "Ollama 模型库", "Hugging Face 模型库",
                "社交软件", "较早版本目录"].includes(name) ? label(name) : name
    }
    function itemTitle(row) {
        // A folder review's app field is a file name. Cache types can also be
        // actual file names, even when they happen to equal a translated label.
        const title = folderReviewMode ? row.app : appLabel(row.app)
        if (modelsMode && row.modelRole) return title + " · " + label(row.modelRole) + " · " + row.type
        const generated = ["根目录其他内容", "账户数据", "诊断日志", "较早版本目录", "聊天数据目录"].includes(row.type)
        const kind = folderReviewMode || (generated && row.type !== row.path.split(/[\\/]/).pop())
            ? message(row.type) : row.type
        return title + " · " + kind
    }
    function amounts(stats) {
        if (!stats) return ""
        return (stats.partial ? label("部分结果") + " · " : "") + label(modelsMode ? "去重合计 %1" : "已测 %1").arg(stats.measured)
            + " · " + label("可回收 %1").arg(stats.eligible)
            + (stats.unmeasured ? " · " + label("%1 项未统计").arg(stats.unmeasured) : "")
    }
    readonly property string scanText: label(downloadMode ? "扫描下载文件" : duplicateMode ? "扫描重复文件"
        : organizerMode ? "扫描快捷方式和空目录" : installerMode ? "扫描安装包"
        : ["扫描","扫描应用缓存","扫描临时文件","扫描模型"][backend.spaceSection] || "扫描")
    spacing: 12
    RowLayout {
        Layout.fillWidth: true
        Text {
            objectName: "cacheInstructions"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            wrapMode: Text.Wrap
            text: page.downloadMode ? appearance.localized("按最后修改时间审阅所选目录第一层的下载文件。", appearance.language)
                : page.duplicateMode ? appearance.localized("按文件大小和 SHA-256 查重，每组至少保留一份独立文件。", appearance.language)
                : page.installerMode ? appearance.localized("查找至少 30 天未修改的安装包，扫描选定目录的第一层。", appearance.language)
                : page.organizerMode ? appearance.localized("查找失效快捷方式和空文件夹，扫描选定目录及可访问的子目录。", appearance.language)
                : backend.spaceSection===2 ? page.label("审阅七天未修改的用户临时文件、DirectX 缓存与缩略图")
                : page.modelsMode ? page.label("按模型族查看分片和共享引用。合计仅计算一次共用文件。")
                : page.label("可重建缓存 · 关闭相关应用后可选\n聊天数据与附件 · 仅供查看占用")
            color: appearance.palette.muted
            font.pixelSize: Math.round(13 * appearance.fontScale)
            lineHeight: 1.3
        }
        GlassButton {
            objectName: "chooseCacheRoot"
            visible:backend.spaceSection!==2
            text:appearance.localized(backend.spaceSection === 1 ? "选择社交目录" : "另选目录", appearance.language)
            iconName:page.narrow && page.rulesMode ? "" : "folder"
            quiet:true
            enabled: !backend.busy && (backend.spaceSection !== 1 || backend.cacheRuleSelection.indexOf("social") >= 0)
            onClicked:backend.chooseCacheRoot()
            DarkTip {
                visible: parent.hovered && backend.spaceSection === 1
                text: appearance.localized("选择微信或 QQ 的迁移数据根目录", appearance.language)
            }
        }
        GlassButton {
            id: rulesButton
            objectName: "cacheRuleButton"
            visible: page.rulesMode
            text: appearance.localized("清理规则", appearance.language) + "  "
                + backend.cacheRuleSelection.length + "/" + backend.cacheRuleCatalog.length
            iconName: page.narrow ? "" : "settings"
            quiet: true
            enabled: !backend.busy
            selected: rulesPopup.opened
            onClicked: rulesPopup.open()
            GlassPopup {
                id: rulesPopup
                objectName: "cacheRulePopup"
                x: Math.max(-rulesButton.x, rulesButton.width - width)
                y: rulesButton.height + 5
                width: Math.min(backend.cachesScanned ? 480 : 380, page.width)
                padding: 12
                focus: true
                onClosed: if (rulesButton.visible && rulesButton.enabled) rulesButton.forceActiveFocus(Qt.PopupFocusReason)
                Connections {
                    target: backend
                    function onCacheSectionChanged() { rulesPopup.close() }
                }
                contentItem: ColumnLayout {
                    spacing: 5
                    RowLayout {
                        Layout.fillWidth:true;Layout.leftMargin:8;spacing:8
                        Text {
                            Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap
                            text:page.label("选择扫描类别")
                            color:appearance.palette.text;font.weight:Font.DemiBold
                            font.pixelSize:Math.round(14*appearance.fontScale)
                        }
                        Text {
                            objectName:"cacheRulesVersion"
                            visible:!!backend.cacheRuleVersion
                            text:page.label("规则版本")+"  "+backend.cacheRuleVersion
                            color:appearance.primaryForeground;font.pixelSize:Math.round(12*appearance.fontScale)
                        }
                    }
                    Repeater {
                        model: page.rulesMode ? backend.cacheRuleCatalog : []
                        delegate: GlassCheckBox {
                            id: ruleCheck
                            required property var modelData
                            readonly property var stats: backend.cacheRuleStats[modelData.key]
                            objectName: "cacheRule_" + modelData.key
                            Layout.fillWidth: true
                            implicitHeight: Math.round(53 * appearance.fontScale)
                            leftPadding: 8
                            spacing: 10
                            enabled: !backend.busy
                            text: appearance.localized(modelData.label, appearance.language)
                            checked: backend.cacheRuleSelection.indexOf(modelData.key) >= 0
                            onClicked: backend.setCacheRule(modelData.key, checked)
                            background: Rectangle {
                                radius: 8
                                color: Qt.alpha(appearance.palette.overlay, ruleCheck.hovered || ruleCheck.visualFocus ? 0.10 : 0.035)
                                Behavior on color {
                                    enabled: appearance.motionScale > 0
                                    ColorAnimation { duration: Math.round(135 * appearance.motionScale) }
                                }
                            }
                            contentItem: Column {
                                leftPadding: ruleCheck.indicator.width + ruleCheck.spacing
                                topPadding: Math.round(7 * appearance.fontScale)
                                spacing: 3
                                Text {
                                    width: parent.width - parent.leftPadding
                                    text: ruleCheck.text
                                    elide: Text.ElideRight
                                    color: appearance.palette.text
                                    font.pixelSize: Math.round(13 * appearance.fontScale)
                                }
                                Text {
                                    width: parent.width - parent.leftPadding
                                    objectName: "cacheRuleStats_" + ruleCheck.modelData.key
                                    text: backend.cachesScanned && ruleCheck.stats
                                        ? page.label("共 %1 项").arg(ruleCheck.stats.count) + " · " + page.amounts(ruleCheck.stats)
                                        : appearance.localized(ruleCheck.modelData.description, appearance.language)
                                    elide: Text.ElideRight
                                    color: ruleCheck.stats?.partial ? appearance.palette.warning : appearance.palette.muted
                                    font.pixelSize: Math.round(11 * appearance.fontScale)
                                    textFormat: Text.PlainText
                                    DarkTip { visible: ruleCheck.hovered && parent.truncated; text: parent.text }
                                }
                            }
                        }
                    }
                }
            }
        }
        GlassButton {
            objectName: "cacheScanAction"
            text: backend.busy ? page.label("处理中…") : page.scanText
            iconName: "refresh"
            primary: true
            enabled: !backend.busy && (!page.rulesMode || backend.cacheRuleSelection.length > 0)
            onClicked: backend.scanCaches()
        }
    }
    RowLayout {
        visible: backend.spaceSection === 1 && !!backend.socialDirectory && backend.cacheRuleSelection.indexOf("social") >= 0
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: appearance.localized("手选位置", appearance.language) + "  " + backend.socialDirectory
            color: appearance.palette.muted
            font.pixelSize: Math.round(12 * appearance.fontScale)
            elide: Text.ElideMiddle
            textFormat: Text.PlainText
        }
        GlassButton {
            objectName: "clearSocialDirectory"
            text: appearance.localized("使用默认位置", appearance.language)
            quiet: true
            implicitHeight: 32
            enabled: !backend.busy
            onClicked: backend.clearSocialDirectory()
        }
    }
    Text {
        objectName: "installerScope"
        visible: page.folderReviewMode
        Layout.fillWidth: true
        text: (page.downloadMode ? backend.downloadDirectory : page.duplicateMode ? backend.duplicateDirectory : page.installerMode
            ? backend.installerDirectory : backend.organizerDirectory) || appearance.localized("尚未选择目录", appearance.language)
        textFormat: Text.PlainText
        elide: Text.ElideMiddle
        color: appearance.palette.text
        font.pixelSize: Math.round(12 * appearance.fontScale)
    }
    RowLayout {
        visible: page.downloadMode
        Layout.fillWidth: true
        Text {
            text: appearance.localized("至少未修改", appearance.language)
            color: appearance.palette.muted
            font.pixelSize: Math.round(12 * appearance.fontScale)
        }
        Repeater {
            model: [7, 30, 90]
            delegate: GlassButton {
                required property int modelData
                objectName: "downloadAge" + modelData
                text: page.label("%1 天").arg(modelData)
                selected: backend.downloadAge === modelData
                quiet: true
                implicitHeight: 32
                enabled: !backend.busy
                onClicked: backend.setDownloadAge(modelData)
            }
        }
        Item { Layout.fillWidth: true }
    }
    RowLayout {
        visible: !!backend.cacheInterruption || (backend.cachesScanned && (!!page.totals?.count || !!backend.cacheRuleVersion))
        Layout.fillWidth: true
        Text {
            objectName: "cacheScopeSummary"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: backend.cacheInterruption && backend.cacheInterruption !== "部分范围未统计"
                ? page.message(backend.cacheInterruption) : page.amounts(page.totals)
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            font.pixelSize: Math.round(12 * appearance.fontScale)
            color: page.totals?.partial || backend.cacheInterruption ? appearance.palette.warning : appearance.palette.muted
        }
        Text {
            objectName:"cacheAppliedVersion";visible:!!backend.cacheRuleVersion
            text:page.label("规则版本")+"  "+backend.cacheRuleVersion
            font.pixelSize:Math.round(11*appearance.fontScale)
            color:appearance.palette.muted
        }
        GlassButton {
            id: scopeButton
            objectName: "cacheScopeButton"
            visible: backend.cacheCoverage.length > 0
            text: page.label("统计范围") + "  " + backend.cacheCoverage.length
            iconName: "info"
            quiet: true
            implicitHeight: 32
            selected: scopePopup.opened
            onClicked: scopePopup.open()
            GlassPopup {
                id: scopePopup
                objectName: "cacheScopePopup"
                parent: Overlay.overlay
                anchors.centerIn: parent
                width: Math.min(580, page.width)
                height: Math.min(400, 140 + Math.max(100, problems.contentHeight))
                modal: true
                padding: 16
                focus: true
                onClosed: if (scopeButton.visible) scopeButton.forceActiveFocus(Qt.PopupFocusReason)
                Connections {
                    target: backend
                    function onCachesChanged() { if (!backend.cacheCoverage.length) scopePopup.close() }
                }
                contentItem: ColumnLayout {
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: page.label("统计范围")
                            Layout.fillWidth: true
                            font.pixelSize: Math.round(16 * appearance.fontScale)
                            font.weight: Font.DemiBold
                            color: appearance.palette.text
                        }
                        GlassButton {
                            objectName: "closeCacheScope"
                            text: "关闭"
                            quiet: true
                            implicitHeight: 32
                            onClicked: scopePopup.close()
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: page.label("仅统计已核验的项目。超出上限的目录可单独分析，结果不计入本次扫描。")
                        color: appearance.palette.muted
                        font.pixelSize: Math.round(12 * appearance.fontScale)
                    }
                    ListView {
                        id: problems
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: scopePopup.visible ? backend.cacheCoverage : []
                        clip: true
                        spacing: 6
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            id: gap
                            required property var modelData
                            required property int index
                            width: ListView.view.width - 10
                            height: gapRow.implicitHeight + 18
                            radius: 9
                            color: Qt.alpha(appearance.palette.overlay, .05)
                            RowLayout {
                                id: gapRow
                                anchors.verticalCenter: parent.verticalCenter
                                x: 12
                                width: parent.width - 24
                                spacing: 10
                                ColumnLayout {
                                    spacing: 3
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    Text {
                                        Layout.fillWidth: true
                                        text: page.appLabel(gap.modelData.app)
                                        textFormat: Text.PlainText
                                        font.pixelSize: Math.round(13 * appearance.fontScale)
                                        color: appearance.palette.text
                                        elide: Text.ElideMiddle
                                    }
                                    Text {
                                        objectName: "cacheScopeReason_" + gap.index
                                        Layout.fillWidth: true
                                        text: appearance.localizedReview(gap.modelData.reason, appearance.language)
                                            + (gap.modelData.limit ? " · " + gap.modelData.limit : "")
                                        color: appearance.palette.warning
                                        textFormat: Text.PlainText
                                        wrapMode: Text.Wrap
                                        font.pixelSize: Math.round(12 * appearance.fontScale)
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        visible: !!text
                                        text: gap.modelData.path
                                        textFormat: Text.PlainText
                                        elide: Text.ElideMiddle
                                        color: appearance.palette.muted
                                        font.pixelSize: Math.round(11 * appearance.fontScale)
                                        HoverHandler { id: pathHover }
                                        DarkTip { visible: pathHover.hovered && parent.truncated; text: parent.text }
                                    }
                                }
                                GlassButton {
                                    objectName: "cacheInspectScope_" + gap.index
                                    text: "分目录查看"
                                    visible: gap.modelData.canBrowse
                                    enabled: !backend.busy && !backend.space.busy
                                    iconName: "disk"
                                    quiet: true
                                    implicitHeight: 34
                                    onClicked: backend.inspectCacheCoverage(gap.index)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: cacheList
            objectName: "appCacheList"
            anchors.fill: parent
            anchors.margins: 7
            clip: true
            spacing: 4
            model: backend.caches
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                readonly property bool groupStart: (page.duplicateMode || page.downloadMode || page.rulesMode) && !!entry.modelData.groupTitle
                    && (entry.index === 0 || backend.caches[entry.index - 1]?.group !== entry.modelData.group)
                readonly property string evidence: (modelData.source ? page.label(modelData.source) + " · " : "")
                    + page.message(modelData.reason)
                width: ListView.view.width - 7
                height: Math.max(76, entryDetails.implicitHeight + 20)
                radius: 10
                color: Qt.alpha(appearance.palette.overlay, 0.039)
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 11
                    GlassCheckBox {
                        objectName: "cacheEntrySelect"
                        enabled: entry.modelData.canClean && !backend.busy
                        checked: entry.modelData.selected
                        onClicked: backend.toggleCache(entry.index, checked)
                    }
                    ColumnLayout {
                        id: entryDetails
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 3
                        Text {
                            objectName: page.rulesMode ? "cacheRuleGroupTitle" : page.downloadMode ? "downloadGroupTitle" : "duplicateGroupTitle"
                            visible: entry.groupStart
                            Layout.fillWidth: true
                            text: page.message(entry.modelData.groupTitle)
                            color: appearance.palette.text
                            font.weight: Font.DemiBold
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                        Text {
                            objectName: "installerVersionDetail"
                            visible: page.installerMode
                            Layout.fillWidth: true
                            text: appearance.localized("修改 ", appearance.language) + (entry.modelData.modified || "—")
                                + " · " + appearance.localized("版本 ", appearance.language) + (entry.modelData.version || "—")
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                        Text {
                            objectName: "shortcutTargetDetail"
                            visible: page.organizerMode && !!entry.modelData.target
                            Layout.fillWidth: true
                            text: appearance.localized("目标 ", appearance.language) + (entry.modelData.target || "")
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                            elide: Text.ElideMiddle
                            textFormat: Text.PlainText
                        }
                        Text {
                            objectName: "downloadFileSource"
                            visible: page.downloadMode
                            Layout.fillWidth: true
                            text: appearance.localized("修改 ", appearance.language) + (entry.modelData.modified || "—")
                                + " · " + appearance.localized(entry.modelData.target || "", appearance.language)
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                objectName: "cacheEntryName_" + entry.index
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                text: page.itemTitle(entry.modelData)
                                color: appearance.palette.text
                                font.pixelSize: Math.round(14 * appearance.fontScale)
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                            }
                            Text {
                                objectName: "socialRiskLabel"
                                visible: !!entry.modelData.risk
                                text: appearance.localized(entry.modelData.risk === "personal" ? "个人数据 · 只读"
                                    : entry.modelData.canClean ? "可重建缓存" : "缓存 · 受保护", appearance.language)
                                color: entry.modelData.risk === "personal" ? appearance.palette.warning : appearance.palette.muted
                                font.pixelSize: Math.round(11 * appearance.fontScale)
                            }
                        }
                        Text {
                            objectName: "cacheEntryReason_" + entry.index
                            Layout.fillWidth: true
                            text: entry.evidence
                            color: entry.modelData.canClean ? appearance.palette.success : appearance.palette.muted
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                        Text {
                            Layout.fillWidth: true
                            text: entry.modelData.path
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                            elide: Text.ElideMiddle
                            textFormat: Text.PlainText
                        }
                    }
                    Text {
                        Layout.preferredWidth: Math.max(85, implicitWidth)
                        objectName: "cacheSize_" + entry.index
                        text: entry.modelData.measured === false ? page.label("未统计") : entry.modelData.size
                        horizontalAlignment: Text.AlignRight
                        color: entry.modelData.measured === false ? appearance.palette.warning : appearance.palette.text
                        font.pixelSize: Math.round(12 * appearance.fontScale)
                    }
                    GlassButton {
                        objectName: "modelDetails_"+entry.index
                        visible: page.modelsMode && !!entry.modelData.modelInfo
                        iconName: "layers"
                        text: page.narrow ? "" : "模型族详情"
                        sideInset: page.narrow ? 6 : 10
                        implicitHeight: 36; quiet: true
                        Accessible.name: page.label("模型族详情")
                        enabled: !backend.busy
                        onClicked: page.familyRequested(entry.index,entry.modelData.path)
                        DarkTip { visible: parent.hovered && page.narrow; text: page.label("模型族详情") }
                    }
                    GlassButton {
                        objectName: "cachePrivacy_" + entry.index
                        visible: backend.spaceSection === 1 && entry.modelData.rule === "browser"
                        iconName: "eye"; implicitWidth: 30; quiet: true
                        Accessible.name: page.label("隐私审阅")
                        enabled: !backend.busy
                        onClicked: backend.reviewBrowserCache(entry.index)
                        DarkTip {visible: parent.hovered; text: page.label("隐私审阅")}
                    }
                    GlassButton {
                        objectName: "cacheExplain_" + entry.index
                        iconName:"info";implicitWidth:29;quiet:true
                        Accessible.name: page.label("解释此项")
                        enabled:!backend.busy
                        onClicked:backend.explainScanItem("cache",entry.index,entry.modelData.path)
                        DarkTip {visible:parent.hovered;text:appearance.localized("解释此项", appearance.language)}
                    }
                    GlassButton {
                        objectName: "cacheInspect_" + entry.index
                        text: appearance.localized(entry.modelData.managed ? "系统存储"
                            : page.folderReviewMode ? "打开目录" : "查看占用", appearance.language)
                        iconName: page.folderReviewMode ? "folder" : "disk"
                        quiet: true
                        enabled: !backend.busy && (!!entry.modelData.managed || (entry.modelData.canBrowse && !backend.space.busy))
                        onClicked: entry.modelData.managed ? backend.showWindowsStorage(entry.modelData.managed.kind)
                            : backend.inspectCacheSpace(entry.index)
                    }
                }
                HoverHandler { id: hover }
                DarkTip {
                    visible: hover.hovered && !page.modelsMode
                    text: entry.modelData.path + (page.organizerMode && entry.modelData.target
                        ? "\n" + page.label("目标 ") + entry.modelData.target : "") + "\n" + entry.evidence
                }
            }
            Text {
                objectName: "cacheEmptyState"
                anchors.centerIn: parent
                visible: !cacheList.count&&!backend.scanActive
                width: parent.width - 20
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: backend.busy ? page.label("正在核验项目…") : backend.cacheInterruption ? page.label("暂无已核验结果") : page.rulesMode && !backend.cacheRuleSelection.length
                    ? appearance.localized("请在清理规则中至少启用一个扫描类别", appearance.language) :
                    backend.cachesScanned ? page.label("未发现支持的项目") : page.label("点击「%1」开始").arg(page.scanText)
                color: appearance.palette.muted
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Text {
            objectName: "cacheSelectedSummary"
            Layout.fillWidth:true
            elide:Text.ElideRight
            text: page.label("已选 %1 项 · %2").arg(backend.cacheCount).arg(backend.cacheSize)
            color: appearance.palette.muted
        }
        GlassButton {
            objectName: "cacheRecycleAction"
            text: appearance.localized("移入回收站…", appearance.language)
            iconName: "trash"
            enabled: backend.cacheCount > 0 && !backend.busy
            onClicked: backend.recycleCaches()
        }
    }
}
