import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "rescuePage"
    signal guidesRequested(bool selectedApp)
    spacing: 12
    readonly property string checkedPath: backend.rescuePath
    readonly property bool pathMatches: pathField.text.trim().replace(/^"+|"+$/g, "") === checkedPath
    readonly property bool narrow: width < 760 * appearance.fontScale
    readonly property var result: pathMatches ? backend.rescueResult : ({})
    readonly property var match: pathMatches ? backend.rescueSelected : ({})
    readonly property var application: match.app || ({})
    readonly property bool ready: !backend.busy && pathMatches
    function label(text) { return appearance.localized(text || "", appearance.language) }
    Connections {
        target: backend
        function onPathRefreshRequested() { backend.locateRescuePath(pathField.text) }
        function onRescueInputChanged(value) { pathField.text = value }
    }

    component DetailText: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
    }

    RowLayout {
        Layout.fillWidth: true
        spacing:8
        TextField {
            id: pathField
            objectName: "rescuePathField"
            Layout.fillWidth: true
            Layout.minimumWidth: 130
            implicitHeight: 40
            leftPadding:12; rightPadding:12
            text: page.checkedPath
            placeholderText: page.label("拖入 EXE、快捷方式或目录，也可粘贴路径")
            Accessible.name: placeholderText
            color: appearance.palette.text
            placeholderTextColor: appearance.palette.muted
            selectByMouse: true
            enabled: !backend.busy
            onAccepted: backend.locateRescuePath(text)
            Keys.onPressed:event=>{
                if (event.matches(StandardKey.Paste) && backend.pasteRescuePath(true))
                    event.accepted = true
            }
            background: Rectangle {
                radius: 10; color: Qt.alpha(appearance.palette.overlay, 0.094)
                border.color: pathField.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.204)
            }
        }
        GlassButton {
            objectName: "rescueLocateAction"
            text: "定位"; iconName: "search"; primary: true
            enabled: !backend.busy && !!pathField.text.trim()
            onClicked: backend.locateRescuePath(pathField.text)
        }
        GlassButton {
            objectName: "rescueFilePickerAction"
            text: page.narrow ? "" : "选文件…"; iconName: "file"
            Accessible.name:page.label("选文件…")
            DarkTip {visible:parent.hovered && page.narrow; text:page.label("选文件…")}
            enabled: !backend.busy; onClicked: backend.chooseRescuePath(false)
        }
        GlassButton {
            objectName: "rescueFolderPickerAction"
            text: page.narrow ? "" : "选目录…"; iconName: "folder"
            Accessible.name:page.label("选目录…")
            DarkTip {visible:parent.hovered && page.narrow; text:page.label("选目录…")}
            enabled: !backend.busy; onClicked: backend.chooseRescuePath(true)
        }
    }
    RowLayout {
        Layout.fillWidth:true; spacing:page.narrow ? 5 : 8
        GlassButton {
            id:windowPick
            objectName:"rescueWindowAction"; text:"拖到窗口"; iconName:"target"
            implicitHeight:35; selected:aim.pressed
            enabled:!backend.busy
            Accessible.description:page.label("按住并拖到目标窗口，松开后核对程序路径。")
            onClicked:backend.locateRescueWindow()
            MouseArea {
                id:aim
                anchors.fill:parent
                acceptedButtons:Qt.LeftButton; preventStealing:true
                cursorShape:pressed ? Qt.CrossCursor : Qt.PointingHandCursor
                onPressed:windowPick.forceActiveFocus(Qt.MouseFocusReason)
                onReleased:backend.locateRescueWindow()
            }
            DarkTip {visible:windowPick.hovered && !aim.pressed; text:windowPick.Accessible.description}
        }
        GlassButton {
            objectName:"rescuePasteAction"; text:"粘贴定位"; iconName:page.narrow ? "" : "copy"; implicitHeight:35
            enabled:!backend.busy; onClicked:backend.pasteRescuePath(false)
            DarkTip {visible:parent.hovered;text:page.label("先复制一个本机文件、文件夹或完整路径。")}
        }
        Item {Layout.fillWidth:true}
        GlassButton {
            objectName: "rescueGuidesAction"; text: "厂商工具"; iconName: page.narrow ? "" : "external"
            implicitHeight:35; enabled: !backend.busy
            onClicked: page.guidesRequested(!!page.application.id)
        }
        GlassButton {
            objectName: "rescueMsiOverview"; text: "MSI 诊断"; iconName: page.narrow ? "" : "settings"; quiet: true
            implicitHeight:35; enabled: !backend.busy; onClicked: backend.openMsi("list")
        }
    }

    DetailText {
        Layout.fillWidth: true
        objectName: "rescuePathStatus"
        color: backend.rescueFeedback && page.pathMatches ? appearance.palette.warning : appearance.palette.muted
        text: aim.pressed ? page.label("按住并拖到目标窗口，松开后核对程序路径。") :
              !page.pathMatches ? page.label("路径已编辑，点击「定位」查看结果。") :
              backend.rescueFeedback ? page.label(backend.rescueFeedback) :
              backend.busy && !page.result.kind ? page.label("正在核对路径、签名与卸载登记…") :
              !page.result.kind ? page.label("无法拖入时，在资源管理器复制文件，再点「粘贴定位」。") :
              page.result.kind === "快捷方式" ? page.label("快捷方式目标") + "  ·  " + page.result.target :
              page.label(page.result.kind === "目录" ? "已核对所选目录" : "已核对所选 EXE")
        wrapMode: page.result.kind==="快捷方式" ? Text.NoWrap : Text.Wrap
        elide: Text.ElideMiddle
        HoverHandler { id: targetHover }
        DarkTip { visible: targetHover.hovered && parent.truncated; text: parent.text }
    }
    DetailText {
        objectName: "rescueSignature"
        Layout.fillWidth: true
        visible: !!page.result.signature
        text: page.label("目标文件签名") + "  ·  " + page.label(page.result.signature)
        wrapMode: Text.Wrap
    }
    DetailText {
        Layout.fillWidth: true
        visible: page.result.complete === false
        text: page.label("部分卸载登记读取受限，匹配结果可供查看。")
        color: appearance.palette.warning
        wrapMode: Text.Wrap
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 12
        GlassPanel {
            Layout.preferredWidth: Math.min(350, page.width * 0.38)
            Layout.minimumWidth: 200
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 14; spacing: 9
                DetailText { text: page.label("关联卸载登记") + (page.result.items ? "  ·  " + page.result.items.length : "") }
                ListView {
                    id: results
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 6
                    model: page.result.items || []
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: candidate
                        required property var modelData
                        objectName: "rescueMatchRow"
                        readonly property bool chosen: page.application.id === modelData.app.id
                        width: ListView.view.width; height: Math.max(63, Math.round(58 * appearance.fontScale)); radius: 10
                        color: !chosen && pointer.hovered ? Qt.alpha(appearance.palette.overlay,.094) : "transparent"
                        border.color: chosen ? "transparent" : Qt.alpha(appearance.palette.overlay,.141)
                        SelectionRow { anchors.fill: parent; visible: candidate.chosen }
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 10; anchors.leftMargin: 18; spacing: 9
                            Image {
                                visible: status === Image.Ready
                                Layout.preferredWidth: 28; Layout.preferredHeight: 28
                                source: candidate.modelData.iconUrl || ""; fillMode: Image.PreserveAspectFit
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                                DetailText { text: candidate.modelData.app.name; color: appearance.palette.text; Layout.fillWidth: true; elide: Text.ElideRight }
                                DetailText { text: page.label(candidate.modelData.evidence[0]); Layout.fillWidth: true; elide: Text.ElideRight }
                            }
                        }
                        HoverHandler { id: pointer; cursorShape: Qt.PointingHandCursor }
                        DarkTip { visible: pointer.hovered; text: candidate.modelData.app.name + "\n" + page.label(candidate.modelData.evidence[0]) }
                        TapHandler { onTapped: backend.selectRescueMatch(candidate.modelData.app.id) }
                        activeFocusOnTab: true
                        Keys.onReturnPressed: backend.selectRescueMatch(modelData.app.id)
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.app.name
                        Accessible.onPressAction: backend.selectRescueMatch(modelData.app.id)
                    }
                    DetailText {
                        anchors.centerIn: parent
                        width: parent.width - 18
                        visible: !results.count
                        text: page.label(page.result.kind ? "未找到与该路径直接相关的卸载登记。" : "定位结果会显示在这里。")
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth: true; Layout.fillHeight: true
            Column {
                anchors.centerIn: parent; width: Math.max(0, parent.width - 44)
                visible: !page.application.id; spacing: 12
                LineIcon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: "target"; width: 30; height: 30; ink: appearance.primaryForeground
                }
                DetailText {
                    width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    text: page.label("选择一条登记查看依据")
                    font.pixelSize: Math.round(13 * appearance.fontScale)
                }
            }
            ScrollView {
                id: details
                visible: !!page.application.id
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                anchors.bottom: actions.visible ? actions.top : parent.bottom
                anchors.margins: 16; clip: true; contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ColumnLayout {
                    width: details.availableWidth; spacing: page.narrow ? 7 : 10
                    DetailText {
                        Layout.fillWidth: true
                        text: page.application.name || ""
                        color: appearance.palette.text
                        font.pixelSize: Math.round(20 * appearance.fontScale); font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }
                    DetailText {
                        Layout.fillWidth: true; visible: !!page.application.id
                        text: [page.application.publisher, page.application.version,
                               page.label(page.application.view === "Registry32" ? "32 位登记" : "64 位登记")].filter(Boolean).join("  ·  ")
                        wrapMode: Text.Wrap
                    }
                    DetailText {
                        Layout.fillWidth: true; visible: !!page.application.id
                        objectName: "rescueEvidence"
                        text: (page.match.evidence || []).map(item => page.label(item)).join("\n")
                        wrapMode: Text.Wrap
                    }
                    DetailText {
                        Layout.fillWidth: true; visible: !!page.application.source
                        text: page.application.source || ""
                        wrapMode: Text.WrapAnywhere
                    }
                    DetailText {
                        Layout.fillWidth: true; visible: !!page.application.location
                        text: page.application.location || ""
                        wrapMode: Text.WrapAnywhere
                    }
                    DetailText {
                        Layout.fillWidth: true
                        visible: !!page.application.id && !page.match.canUninstall && page.result.complete
                        text: page.label(page.application.readOnly ? "此登记受保护，仅供核对。" : "暂无法定位该登记的本机卸载程序。")
                        wrapMode: Text.Wrap
                    }
                }
            }
            ColumnLayout {
                id: actions
                anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                anchors.margins: 16; spacing: 7
                visible: !!page.application.id
                readonly property bool compact: width < 435 * appearance.fontScale
                GlassButton {
                    objectName: "rescueUninstallAction"
                    text: "运行原卸载器…"; iconName: "trash"; primary: true
                    enabled: page.ready && !!page.match.canUninstall
                    Layout.fillWidth: true; onClicked: backend.useRescueMatch("uninstall")
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    GlassButton {
                        objectName: "rescueReviewAction"
                        text: "审阅残留"; iconName: actions.compact ? "" : "layers"; Layout.fillWidth: true
                        enabled: page.ready && !!page.match.canReview
                        onClicked: backend.useRescueMatch("review")
                    }
                    GlassButton {
                        objectName: "rescueMsiAction"
                        visible: !!page.application.msiProduct
                        text: actions.compact ? "MSI" : "MSI 诊断"; iconName: actions.compact ? "" : "settings"
                        Layout.fillWidth: true; Accessible.name: page.label("MSI 诊断")
                        DarkTip { visible: actions.compact && parent.hovered; text: page.label("MSI 诊断") }
                        enabled: page.ready; onClicked: backend.openMsi("rescue")
                    }
                    GlassButton {
                        objectName: "rescueWebsiteAction"
                        text: "产品网站"; iconName: actions.compact ? "" : "external"; Layout.fillWidth: true
                        enabled: page.ready && !!page.match.website
                        onClicked: backend.useRescueMatch("website")
                    }
                }
            }
        }
    }
}
