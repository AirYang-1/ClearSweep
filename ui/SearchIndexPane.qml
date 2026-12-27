import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "searchIndexReview"
    readonly property var report: backend.indexReview
    readonly property bool narrow: width < 675 * appearance.fontScale
    function label(key) { return appearance.localized(key || "", appearance.language) }
    spacing: 10

    component Copy: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }

    RowLayout {
        spacing: 9
        GlassButton {
            objectName: "leaveIndex"
            iconName: "previous"; quiet: true; implicitHeight: 35; sideInset: 9
            text: page.narrow ? "" : "返回工具"
            Accessible.name: page.label("返回工具")
            enabled: !backend.busy
            onClicked: backend.showIndexReview(false)
            DarkTip { visible: page.narrow && parent.hovered; text: page.label("返回工具") }
        }
        Copy {
            objectName: "indexTitle"
            text: page.label("搜索索引")
            color: appearance.palette.text
            font.pixelSize: Math.round(17 * appearance.fontScale)
            font.weight: Font.DemiBold
        }
        GlassButton {
            objectName: "indexRefresh"; text: page.narrow ? "" : "重新读取"
            iconName: "refresh"; quiet: true; implicitHeight: 35; sideInset: 9
            Accessible.name: page.label("重新读取")
            enabled: !backend.busy
            onClicked: backend.showIndexReview(true)
            DarkTip { visible: parent.hovered; text: page.label("重新读取") + "  ·  F5" }
        }
        GlassButton {
            objectName: "indexAuthorize"
            visible: !!page.report.canInspect
            text: "授权查看索引占用"
            iconName: page.narrow ? "" : "search"; implicitHeight: 35; sideInset: 11
            enabled: !backend.busy
            onClicked: backend.requestIndexReview()
        }
    }

    Flickable {
        id: viewport
        objectName: "indexScroll"
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true; boundsBehavior: Flickable.StopAtBounds
        contentWidth: width; contentHeight: content.implicitHeight
        ScrollBar.vertical: ScrollBar { width: 6 }
        ColumnLayout {
            id: content
            width: Math.max(0,viewport.width - 10)
            spacing: 10
            GlassPanel {
                Layout.fillWidth: true
                implicitHeight: info.implicitHeight + 28
                ColumnLayout {
                    id: info
                    anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: 16
                    spacing: 9
                    RowLayout {
                        LineIcon { name: "search"; ink: appearance.primaryForeground }
                        Copy {
                            text: page.label("索引数据库")
                            font.pixelSize: Math.round(14 * appearance.fontScale)
                            font.weight: Font.DemiBold; color: appearance.palette.text
                        }
                        Rectangle {
                            implicitHeight: service.implicitHeight + 10
                            implicitWidth: service.implicitWidth + 18
                            radius: 7; color: Qt.alpha(appearance.accentColor,0.1)
                            Text {
                                id: service
                                objectName: "indexService"
                                anchors.centerIn: parent
                                text: "WSearch  ·  " + page.label(page.report.service)
                                font.pixelSize: Math.round(12 * appearance.fontScale)
                                color: appearance.primaryForeground
                            }
                        }
                    }
                    Copy {
                        objectName: "indexPath"
                        visible: !!page.report.directory
                        text: page.label(page.report.source === "configured" ? "系统配置位置" : "默认位置")
                            + "  ·  " + (page.report.directory || "")
                        wrapMode: Text.NoWrap; elide: Text.ElideMiddle
                        HoverHandler { id: pathHover }
                        DarkTip { visible: pathHover.hovered && parent.truncated; text: parent.text }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: entries.implicitHeight + 20
                        color: Qt.alpha(appearance.palette.overlay, .045)
                        radius: 10
                        ColumnLayout {
                            id: entries
                            anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: 12; spacing: 7
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 3; columnSpacing: 12; rowSpacing: 8
                                Copy { text: page.label("文件名"); Layout.preferredWidth: 210 }
                                Copy { text: page.label("文件长度"); Layout.preferredWidth: 160; horizontalAlignment: Text.AlignRight }
                                Copy { text: page.label("磁盘占用"); Layout.preferredWidth: 170; horizontalAlignment: Text.AlignRight }
                                Repeater {
                                    model: 6
                                    delegate: Copy {
                                        required property int index
                                        readonly property int columnNumber: index % 3
                                        readonly property int rowNumber: Math.floor(index / 3)
                                        readonly property var file: (page.report.rows || [])[rowNumber]
                                        readonly property bool measured: file?.state === "ready"
                                        objectName: "indexValue"+rowNumber+"_"+columnNumber
                                        Layout.preferredWidth: [210,160,170][columnNumber]
                                        text: columnNumber === 0 ? ["Windows.db", "Windows.edb"][rowNumber]
                                            : columnNumber === 1 ? (file?.logical || "—")
                                            : !file ? "—" : measured ? file.size : page.label(file.status)
                                        color: columnNumber === 2 && measured ? appearance.primaryForeground
                                            : columnNumber === 0 || measured ? appearance.palette.text : appearance.palette.muted
                                        font.weight: columnNumber===2 && measured ? Font.DemiBold : Font.Normal
                                        font.pixelSize: Math.round((measured ? 14 : 12) * appearance.fontScale)
                                        horizontalAlignment: columnNumber ? Text.AlignRight : Text.AlignLeft
                                    }
                                }
                            }
                        }
                    }
                    Copy {
                        objectName: "indexMessage"
                        text: page.label(page.report.message)
                        color: page.report.restricted || ["blocked","error","unavailable"].includes(page.report.state)
                            ? appearance.palette.warning : appearance.palette.muted
                    }
                    Copy {
                        text: page.label("仅核对这两个文件。压缩或稀疏文件的磁盘占用可能小于文件长度。")
                    }
                }
            }
            GlassPanel {
                Layout.fillWidth: true
                implicitHeight: action.implicitHeight + 28
                ColumnLayout {
                    id: action
                    anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    anchors.margins: 16; spacing: 8
                    RowLayout {
                        Copy {
                            text: page.label("在 Windows 中重建")
                            font.pixelSize: Math.round(14 * appearance.fontScale)
                            font.weight: Font.DemiBold; color: appearance.palette.text
                        }
                        GlassButton {
                            objectName: "indexOptions"; text: "打开索引选项"
                            iconName: "external"; implicitHeight: 35; sideInset: 10; primary: true
                            enabled: !backend.busy
                            onClicked: backend.openSystemTool(2)
                            onActiveFocusChanged: if (activeFocus) viewport.contentY = Math.max(0, viewport.contentHeight-viewport.height)
                        }
                    }
                    Copy {
                        objectName: "indexImpact"
                        text: page.label("先在「修改」中核对索引范围。需要重建时，选择「高级 → 重建」。期间搜索结果可能不完整，磁盘活动也会增加。")
                    }
                    Copy { text: page.label("此按钮仅打开系统面板。ClearSweep 不会重建索引或更改服务状态。") }
                }
            }
        }
    }
}
