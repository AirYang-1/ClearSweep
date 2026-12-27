import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: pane
    objectName: "systemProtectionPane"
    readonly property var result: backend.systemProtection
    readonly property string stateName: result.state || ""
    readonly property bool pending: stateName === "loading"
    readonly property bool verified: stateName === "created"
    readonly property bool listed: stateName === "ready" || verified
    function trLabel(s) { return appearance.localized(s, appearance.language) }
    spacing: 12

    component Copy: Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        wrapMode: Text.Wrap
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
    }

    GlassPanel {
        Layout.fillWidth: true
        implicitHeight: head.implicitHeight + 30
        ColumnLayout {
            id: head
            anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            anchors.margins: 17
            spacing: 8
            RowLayout {
                spacing: 10
                LineIcon { name: "restore"; ink: appearance.primaryForeground }
                Copy {
                    text: pane.trLabel("Windows 还原点")
                    font.pixelSize: Math.round(16 * appearance.fontScale)
                    font.weight: Font.DemiBold
                    color: appearance.palette.text
                }
                GlassButton {
                    objectName: "refreshProtection"
                    iconName: "refresh"; text: "重新读取"
                    implicitHeight: 36; sideInset: 10; quiet: true
                    enabled: !backend.busy
                    onClicked: backend.refresh()
                }
                GlassButton {
                    objectName: "createRestorePoint"
                    text: "创建还原点"; iconName: "restore"; primary: true
                    implicitHeight: 36; sideInset: 12
                    enabled: pane.result.canCreate && !backend.busy
                    onClicked: backend.requestSystemProtection(true)
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                Copy {
                    objectName: "restorePointStatus"
                    text: pane.trLabel(pane.result.message || "")
                    color: pane.verified ? appearance.palette.success
                           : pane.pending || pane.listed ? appearance.palette.muted : appearance.palette.warning
                    Accessible.role: Accessible.StaticText
                }
                GlassButton {
                    objectName: "readProtectedPoints"
                    visible: pane.result.canInspect
                    text: "授权查看还原点"; iconName: "eye"
                    enabled: !backend.busy
                    implicitHeight: 36; sideInset: 10
                    onClicked: backend.requestSystemProtection(false)
                }
            }
            Copy {
                visible: !backend.machineActionsAvailable
                text: pane.trLabel("请使用本机固定磁盘上的 ClearSweep 单文件程序完成此操作。")
            }
        }
    }

    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 16
            spacing: 8
            RowLayout {
                visible: points.count > 0
                Copy {
                    objectName: "restorePointCount"
                    text: pane.trLabel("显示 %1 / %2 项").arg(points.count).arg(pane.result.total)
                }
                Copy {
                    Layout.fillWidth: false
                    text: pane.trLabel("序号与本地时间")
                    horizontalAlignment: Text.AlignRight
                }
            }
            ListView {
                id: points
                objectName: "restorePointList"
                Layout.fillWidth: true; Layout.fillHeight: true
                visible: count > 0
                clip: true
                model: pane.result.rows
                spacing: 4
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: line
                    required property var modelData
                    required property int index
                    readonly property bool fresh: pane.result.newSequence === modelData.sequence
                    width: points.width - 12
                    height: Math.max(56, pointContent.implicitHeight + 16)
                    color: Qt.alpha(line.fresh ? appearance.palette.success : appearance.palette.overlay,
                                    line.fresh ? .10 : hit.hovered ? .075 : .028)
                    radius: 9
                    Behavior on color { ColorAnimation { duration: Math.round(125 * appearance.motionScale) } }
                    HoverHandler { id: hit }
                    RowLayout {
                        id: pointContent
                        anchors.left: parent.left; anchors.right: parent.right
                        anchors.leftMargin: 12; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
                        spacing: 12
                        LineIcon {
                            name: line.fresh ? "check" : "clock"
                            ink: line.fresh ? appearance.palette.success : appearance.primaryForeground
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 3
                            Copy {
                                id: pointTitle
                                objectName: "restorePointTitle"+line.index
                                text: line.modelData.title || pane.trLabel("未命名还原点")
                                color: appearance.palette.text
                                font.pixelSize: Math.round(13 * appearance.fontScale)
                                wrapMode: Text.NoWrap; elide: Text.ElideRight
                                DarkTip { visible: hit.hovered && pointTitle.truncated; text: pointTitle.text }
                            }
                            Copy {
                                text: pane.trLabel(line.modelData.category) + "  ·  " + line.modelData.kind
                            }
                        }
                        ColumnLayout {
                            spacing: 3
                            Copy { Layout.fillWidth: false; Layout.alignment: Qt.AlignRight; text: "#"+line.modelData.sequence }
                            Copy { Layout.fillWidth: false; Layout.alignment: Qt.AlignRight; text: line.modelData.time }
                        }
                    }
                }
            }
            ColumnLayout {
                visible: !points.count
                Layout.fillHeight: true; Layout.fillWidth: true
                spacing: 10
                Item { Layout.fillHeight: true }
                LineIcon {
                    Layout.alignment: Qt.AlignHCenter
                    name: pane.pending ? "refresh" : "layers"
                    ink: appearance.primaryForeground
                    Layout.preferredWidth: 28; Layout.preferredHeight: 28
                    RotationAnimator on rotation {
                        running: pane.pending && appearance.motionScale > 0 && pane.visible
                        from: 0; to: 360; duration: 1200; loops: Animation.Infinite
                    }
                }
                Copy {
                    horizontalAlignment: Text.AlignHCenter
                    color: appearance.palette.text
                    text: pane.trLabel(pane.pending ? "正在等待 Windows 返回结果" : "在 Windows 中管理系统保护")
                    font.pixelSize: Math.round(14 * appearance.fontScale)
                }
                Copy {
                    Layout.maximumWidth: Math.max(1, pane.width-86)
                    Layout.alignment: Qt.AlignHCenter
                    horizontalAlignment: Text.AlignHCenter
                    text: pane.trLabel("在系统保护中核对磁盘、可用空间和恢复选项。仅打开窗口不会启动还原。")
                }
                Item { Layout.fillHeight: true }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: appearance.palette.line }
            RowLayout {
                spacing: 12
                Copy {
                    text: pane.trLabel("还原点用于恢复系统设置。请另行备份个人文件和重要登记。")
                }
                GlassButton {
                    objectName: "openWindowsProtection"
                    text: "打开系统保护"; iconName: "external"
                    enabled: !backend.busy
                    implicitHeight: 36; sideInset: 10
                    onClicked: backend.openSystemProtection()
                }
            }
        }
    }
}
