import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "installTrackingPage"
    readonly property var tracker: backend.tracking
    readonly property var summary: tracker.overview
    readonly property var result: tracker.results
    readonly property bool draft: tracker.phase === "draft"
    readonly property bool waiting: tracker.phase === "waiting"
    readonly property bool review: tracker.phase === "review"
    readonly property bool ready: !tracker.busy && !backend.busy && !backend.uninstallQueue.running
    readonly property bool compact: width < 785 * appearance.fontScale
    property var stages: ({baseline:"正在建立基线", launch:"正在打开安装包", compare:"正在比较前后变化", save:"正在保存跟踪记录",note:"正在保存标注",inspect:"正在核对当前归属"})
    function label(key) { return appearance.localized(key, appearance.language) }
    function search(kind, number) {
        tracker.search(query.text,kind,number)
        list.positionViewAtBeginning()
    }
    spacing: 12
    component Caption: Text {
        textFormat: Text.PlainText
        color: appearance.palette.muted
        font.pixelSize: Math.round(13 * appearance.fontScale)
        elide: Text.ElideRight
        Layout.fillWidth: true; Layout.minimumWidth: 0
    }
    component Headline: Caption {
        color: appearance.palette.text
        font.pixelSize: Math.round(17 * appearance.fontScale)
        font.weight: Font.DemiBold
    }
    component Input: TextField {
        id: entry
        Layout.fillWidth: true; Layout.minimumWidth: 48
        implicitHeight: 38; leftPadding: 12; rightPadding: 12
        color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
        selectByMouse: true
        background: Rectangle {
            radius: 9
            color: Qt.alpha(appearance.palette.overlay,.065)
            border.color: entry.activeFocus ? appearance.primaryForeground : appearance.palette.line
        }
    }

    GlassPanel {
        Layout.fillWidth: true
        implicitHeight: heading.implicitHeight+30
        RowLayout {
            id: heading
            anchors.fill: parent; anchors.margins: 15
            spacing: 14
            Rectangle {
                height: 46; width: 46; radius: 14
                visible: !page.compact || !page.review
                color: Qt.alpha(appearance.accentColor,.13)
                LineIcon { anchors.centerIn: parent; name: page.review ? "check" : "layers"; ink: appearance.primaryForeground; width: 24; height: 24 }
            }
            ColumnLayout {
                spacing: 5; Layout.fillWidth: true
                Headline {
                    objectName: "trackingHeader"
                    text: page.draft && page.tracker.stage!=="install" ? page.label(page.tracker.stage==="firstRun"?"首启续录":"更新续录") :
                          page.label(page.draft?"新建跟踪":page.review?"变化审阅":page.waiting?"基线已就绪":page.stages[page.tracker.phase]||"安装跟踪")
                }
                Caption {
                    text: page.draft ? page.label("按需比较安装前后的文件与卸载登记。") :
                          page.tracker.busy ? page.label("请等待本次操作完成。") :
                          page.compact && (page.summary.when||"").length===30 ? page.summary.when.slice(11) : page.summary.when || ""
                }
            }
            GlassButton {
                objectName: "trackingLibrary"
                visible: page.draft || (page.review && page.tracker.saved)
                text: page.compact && page.review ? "" : "日志库"; iconName: "clock"
                Accessible.name: page.label("跟踪日志库")
                implicitHeight: 36; enabled: page.ready; onClicked: backend.trackingLogs.show()
                DarkTip {visible: parent.hovered && !parent.text; text: page.label("跟踪日志库")}
            }
            GlassButton {
                objectName: "trackingScope"
                visible: page.waiting || page.review
                text: "跟踪范围"; iconName: page.compact ? "" : "info"; quiet: true
                implicitHeight: 36; onClicked: page.tracker.showScope()
            }
            GlassButton {
                objectName: "trackingLog"
                visible: page.review; enabled: page.ready
                text: page.tracker.saved ? "定位日志" : "重试保存"
                iconName: page.compact ? "" : page.tracker.saved ? "folder" : "refresh"
                implicitHeight: 36; onClicked: page.tracker.saved ? page.tracker.openLog() : page.tracker.retrySave()
            }
            GlassButton {
                objectName: "trackingReset"
                visible: page.waiting || page.review || (page.draft && page.tracker.stage!=="install"); enabled: page.ready
                text: page.draft ? "取消续录" : page.tracker.saved ? "新建跟踪" : "放弃跟踪"; quiet: !page.tracker.saved
                implicitHeight: 36; onClicked: page.tracker.reset()
            }
        }
    }
    Caption {
        objectName: "trackingError"
        visible: !!text; color: appearance.palette.warning
        text: page.label(page.tracker.error)
        wrapMode: Text.WrapAnywhere; maximumLineCount: 3
    }
    GlassPanel {
        visible: !page.review
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            visible: page.draft
            anchors.fill: parent; anchors.margins: page.compact ? 18 : 24
            spacing: 10
            Headline { text: page.label("跟踪目录"); font.pixelSize: Math.round(14 * appearance.fontScale) }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Input {
                    id: directory
                    objectName: "trackingDirectory"
                    text: page.tracker.directory; maximumLength: 2048
                    placeholderText: page.label("输入安装目录，留空只比较卸载登记")
                    Accessible.name: page.label("跟踪目录"); enabled: page.ready
                    onTextEdited: page.tracker.editDirectory(text)
                }
                GlassButton {
                    objectName: "trackingChooseDirectory"
                    text: "选择目录"; iconName: "folder"; implicitHeight: 38; enabled: page.ready
                    onClicked: page.tracker.choose(false)
                }
            }
            Headline { text: page.label("安装包（可选）"); font.pixelSize: Math.round(14 * appearance.fontScale); Layout.topMargin: 6 }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Caption {
                    text: page.tracker.package || page.label("也可以建立基线后自行安装。")
                    elide: Text.ElideMiddle
                    color: page.tracker.package ? appearance.palette.text : appearance.palette.muted
                }
                GlassButton {
                    visible: !!page.tracker.package
                    objectName: "trackingClear"
                    text: "清除"; implicitHeight: 38; quiet: true; enabled: page.ready
                    onClicked: page.tracker.clearPackage()
                }
                GlassButton {
                    objectName: "trackingChoosePackage"
                    text: "选择安装包"; iconName: "file"; implicitHeight: 38; enabled: page.ready
                    onClicked: page.tracker.choose(true)
                }
            }
            GlassCheckBox {
                id: observationOption; objectName: "observeInstaller"
                Layout.fillWidth: true; implicitHeight: Math.max(34,contentItem.implicitHeight+6)
                checked: page.tracker.observe; enabled: page.ready
                text: page.label("同时核对安装器子进程与同期 MSI 事件")
                onClicked: page.tracker.setObserve(checked)
                contentItem: Text {
                    text: observationOption.text; leftPadding: 31; verticalAlignment: Text.AlignVCenter
                    font.pixelSize: Math.round(13*appearance.fontScale)
                    wrapMode: Text.Wrap; color: appearance.palette.text
                }
            }
            Caption {
                visible: observationOption.checked
                text: page.label("仅观察从此处打开的安装器，最多 30 分钟。比较时核对最近一小时内的本次 MSI 成功事件。")
                wrapMode: Text.Wrap
                font.pixelSize: Math.round(12*appearance.fontScale)
            }
            Item { Layout.fillHeight: true }
            Caption {
                wrapMode: Text.Wrap
                text: page.label("仅在本机记录路径、文件标识、大小、修改时间和卸载登记差异，不保存文件内容。请只选择目标软件的目录。")
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                Caption { text: page.label("建立基线不会启动安装包。"); wrapMode: Text.Wrap }
                GlassButton {
                    objectName: "trackingBegin"
                    text: "建立基线"; iconName: "layers"; primary: true; enabled: page.ready
                    onClicked: page.tracker.begin()
                }
            }
        }
        ColumnLayout {
            visible: page.waiting
            anchors.fill: parent; anchors.margins: 22; spacing: 12
            Headline { text: page.tracker.directory || page.label("仅登记"); elide: Text.ElideMiddle }
            Caption { text: page.summary.counts || "" }
            Caption { visible: !!text; text: page.summary.gaps || ""; color: appearance.palette.warning; wrapMode: Text.Wrap }
            Caption { visible: !!text; text: page.tracker.package; elide: Text.ElideMiddle }
            Item { Layout.fillHeight: true }
            Caption {
                visible: page.tracker.launchState !== "manual"
                color: page.tracker.launchState==="uncertain" ? appearance.palette.warning : appearance.palette.text
                text: page.label(page.tracker.launchState==="uncertain"?"未能确认启动结果，请检查安装窗口，不会重复启动。":"已请求打开安装包，请自行确认安装结果。")
                wrapMode: Text.Wrap
            }
            Caption {
                text: page.label("请先完成或取消安装，再回来比较。期间尽量避免其他安装或更新。")
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                GlassButton {
                    objectName: "trackingLaunch"
                    visible: !!page.tracker.package && page.tracker.launchState==="manual"
                    text: "打开安装包"; iconName: "external"; enabled: page.ready
                    onClicked: page.tracker.askLaunch()
                }
                GlassButton {
                    objectName: "trackingFinish"
                    text: "比较变化"; iconName: "layers"; primary: true; enabled: page.ready
                    onClicked: page.tracker.finish()
                }
            }
        }
        ColumnLayout {
            visible: page.tracker.busy; anchors.centerIn: parent; width: parent.width-32; spacing: 20
            BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: page.tracker.busy }
            Caption {
                horizontalAlignment: Text.AlignHCenter; color: appearance.palette.text
                text: page.label(page.tracker.progress.stage || page.stages[page.tracker.phase] || "安装跟踪")
                      + (page.tracker.progress.count ? "  ·  "+page.tracker.progress.count : "")
            }
            GlassButton {
                objectName: "trackingStop"
                visible: page.tracker.phase==="baseline" || page.tracker.phase==="compare" || page.tracker.phase==="inspect"
                Layout.alignment: Qt.AlignHCenter; text: "停止"
                enabled: page.tracker.progress.stage!=="正在停止…"
                onClicked: page.tracker.stop()
            }
        }
    }
    GlassPanel {
        visible: page.review
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 16; spacing: 9
            Caption {
                objectName: "trackingCounts"; color: appearance.palette.text; font.weight: Font.DemiBold
                text: page.review ? page.summary.counts || "" : ""
            }
            Caption {
                color: page.summary.incomplete ? appearance.palette.warning : appearance.palette.muted
                text: (page.summary.incomplete ? page.label("仅部分结果，请查看跟踪范围。")+"  " : "")
                      +page.label("同期变化不代表由安装器产生。选择一项核对前后详情。")
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                Input {
                    id: query; objectName: "trackingSearch"
                    placeholderText: page.label(page.compact?"搜索":"按文件、路径或软件名搜索")
                    Accessible.name: placeholderText; maximumLength: 256
                    text: page.result.query || ""
                    onTextEdited: page.search(page.result.kind,1)
                }
                Repeater {
                    model: [{key:"all",title:"全部"},{key:"registry",title:"卸载登记"},{key:"files",title:"文件和目录"},{key:"affinity",title:"同期安装"}]
                    delegate: GlassButton {
                        required property var modelData
                        objectName: "trackingFilter_"+modelData.key
                        sideInset: page.compact?8:16
                        visible: modelData.key!=="affinity" || page.result.affinity>0
                        implicitHeight: 36; text: page.compact && modelData.key==="files" ? "文件" : modelData.title; quiet: true
                        selected: page.result.kind===modelData.key
                        onClicked: page.search(modelData.key,1)
                    }
                }
            }
            ListView {
                id: list
                objectName: "trackingChanges"
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 5
                model: page.result.rows || []
                ScrollBar.vertical: ScrollBar {}
                delegate: GlassButton {
                    id: change
                    required property var modelData
                    objectName: "trackingChange_"+modelData.index
                    width: list.width-10; height: Math.round(58*appearance.fontScale); quiet: true
                    Accessible.name: page.label(modelData.label)+" "+modelData.title
                    onClicked: page.tracker.detail(modelData.index)
                    contentItem: RowLayout {
                        spacing: 12
                        LineIcon { Layout.leftMargin: 10; name: change.modelData.kind==="文件"?"file":change.modelData.kind==="文件夹"?"folder":"layers"; ink: appearance.palette.muted }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Caption { text: change.modelData.title; color: appearance.palette.text; font.weight: Font.DemiBold }
                            Caption { text: change.modelData.path===change.modelData.title ? page.label(change.modelData.kind) : change.modelData.path; elide: Text.ElideMiddle; font.pixelSize: Math.round(11*appearance.fontScale) }
                        }
                        Caption { visible: change.modelData.shared && !page.compact; Layout.fillWidth: false; color: appearance.palette.warning; text: page.label("可能共用") }
                        Caption {
                            Layout.fillWidth: false
                            color: change.modelData.code==="added"?appearance.palette.success:change.modelData.code==="changed"?appearance.primaryForeground:appearance.palette.warning
                            text: page.label(change.modelData.label)
                        }
                        GlassButton {
                            objectName: "checkTracked_"+change.modelData.index
                            visible: !!change.modelData.action && page.result.kind!=="affinity"
                            enabled: page.ready; sideInset: 10; implicitHeight: 32
                            text: change.modelData.action; quiet: change.modelData.action==="查看条件"
                            onClicked: page.tracker.checkAction(page.result.session,change.modelData.index)
                        }
                        GlassButton {
                            objectName: "assignRole_"+change.modelData.index
                            visible: page.result.kind==="affinity" && page.tracker.saved; enabled: page.ready
                            text: change.modelData.role==="unset" ? "标注归属" : change.modelData.roleText
                            selected: change.modelData.role!=="unset"; sideInset: 10; implicitHeight: 32
                            onClicked: {
                                chooseRole.sessionId=page.result.session
                                chooseRole.selectedIndex=change.modelData.index
                                chooseRole.itemTitle=change.modelData.title
                                chooseRole.choice=change.modelData.role
                                chooseRole.open()
                            }
                        }
                        LineIcon { name: "chevron"; ink: appearance.palette.muted; Layout.rightMargin: 10 }
                    }
                }
                Caption {
                    anchors.centerIn: parent; visible: list.count===0; width: parent.width; horizontalAlignment: Text.AlignHCenter
                    text: page.label(page.result.query || page.result.kind!=="all" ? "没有符合筛选条件的变化" :
                                page.summary.incomplete?"本次范围内没有可显示的差异":"未观察到变化")
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Caption { text: page.label("共 %1 项").arg(page.result.total || 0) }
                GlassButton {
                    objectName: "trackingContinue"; text: "续录"; iconName: "clock"; implicitHeight: 34
                    visible: page.tracker.saved; enabled: page.ready; onClicked: continueDialog.open()
                }
                GlassButton {
                    objectName: "trackingPrevious"; visible: page.result.pages>1
                    implicitWidth: 34; implicitHeight: 32; iconName: "previous"; Accessible.name: page.label("上一页")
                    enabled: page.result.page>1; onClicked: page.search(page.result.kind,page.result.page-1)
                }
                Caption { visible: page.result.pages>1; Layout.fillWidth: false; text: page.result.page+" / "+page.result.pages }
                GlassButton {
                    objectName: "trackingNext"; visible: page.result.pages>1
                    implicitWidth: 34; implicitHeight: 32; iconName: "next"; Accessible.name: page.label("下一页")
                    enabled: page.result.page<page.result.pages; onClicked: page.search(page.result.kind,page.result.page+1)
                }
            }
        }
    }
    GlassDialog {
        id: chooseRole
        objectName: "trackingRoleDialog"
        modal: true; focus: true; parent: Overlay.overlay
        anchors.centerIn: parent; width: Math.min(462,parent.width-40); padding: 21
        property string sessionId: ""
        property int selectedIndex: -1
        property string itemTitle: ""
        property string choice: "unset"
        contentItem: ColumnLayout {
            spacing: 13
            Headline { text: page.label("标注软件归属") }
            Caption { text: chooseRole.itemTitle; color: appearance.palette.text; wrapMode: Text.WrapAnywhere; maximumLineCount: 3 }
            Caption {
                text: page.label("每次跟踪只标一个主程序。标注单独保存，不会改写原日志或授权删除。")
                wrapMode: Text.Wrap
            }
            GridLayout {
                columns: 2; columnSpacing: 8; rowSpacing: 8; Layout.fillWidth: true
                Repeater {
                    model: [{key:"main",name:"主程序"},{key:"extra",name:"附带软件"},{key:"independent",name:"同期独立安装"},{key:"unset",name:"未标注"}]
                    delegate: GlassButton {
                        required property var modelData
                        objectName: "trackingRole_"+modelData.key
                        Layout.fillWidth: true; Layout.preferredWidth: 1; sideInset: 7; implicitHeight: 40
                        selected: chooseRole.choice===modelData.key
                        text: modelData.name
                        onClicked: chooseRole.choice=modelData.key
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: 8
                Item { Layout.fillWidth: true }
                GlassButton { text: "取消"; quiet: true; onClicked: chooseRole.close() }
                GlassButton {
                    objectName: "saveTrackingRole"
                    text: "保存标注"; primary: true; enabled: page.ready
                    onClicked: {
                        chooseRole.close()
                        page.tracker.markRole(chooseRole.sessionId,chooseRole.selectedIndex,chooseRole.choice)
                    }
                }
            }
        }
    }
    GlassDialog {
        id: continueDialog
        objectName: "trackingContinueDialog"
        modal: true; focus: true; parent: Overlay.overlay
        anchors.centerIn: parent; width: Math.min(450,parent.width-40); padding: 21
        contentItem: ColumnLayout {
            spacing: 14
            Headline { text: page.label("续录同一批次") }
            Caption {
                text: page.label("新记录会关联当前会话。请先核对目录、建立新基线，再首次打开或更新软件。")
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                GlassButton { objectName: "firstRunTracking"; Layout.fillWidth: true; text: "首启续录"; onClicked: {continueDialog.close();page.tracker.follow("firstRun")} }
                GlassButton { objectName: "updateTracking"; Layout.fillWidth: true; text: "更新续录"; onClicked: {continueDialog.close();page.tracker.follow("update")} }
            }
            GlassButton { text: "取消"; quiet: true; Layout.alignment: Qt.AlignRight; onClicked: continueDialog.close() }
        }
    }
}
