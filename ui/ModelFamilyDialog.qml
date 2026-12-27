import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: family
    objectName: "modelFamilyDialog"
    property var info: ({})
    function label(value) { return appearance.localized(value || "", appearance.language) }
    function present(index, path) {
        const data = backend.modelFamily(index, path)
        if (!data.family) return
        info = data
        open()
    }
    function detailLine(data) {
        let parts = [data.app, label(data.category), label("%1 个文件").arg(data.files)]
        if (data.snapshots) parts.push(label("%1 个快照").arg(data.snapshots))
        if (data.expected) parts.push(label("分片 %1/%2").arg(data.shards).arg(data.expected))
        if (data.missing) parts.push(label("%1 个引用缺失").arg(data.missing))
        return parts.join("  ·  ")
    }
    modal: true
    focus: true
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(754, parent.width - 44)
    height: Math.min(580, parent.height - 36)
    padding: 20
    Overlay.modal: Rectangle { color: "#99060609"; radius: 18 }
    onClosed: info = ({})
    Connections {
        target: backend
        function onCachesChanged() { if (family.visible) family.close() }
    }

    component Copy: Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        wrapMode: Text.Wrap
    }
    component Caption: Copy {
        wrapMode: Text.NoWrap
        elide: Text.ElideMiddle
        HoverHandler { id: hover }
        DarkTip { visible: hover.hovered && parent.truncated; text: parent.text }
    }

    contentItem: Loader {
        active: family.visible && !!family.info.family
        sourceComponent: ColumnLayout {
            spacing: 10
            RowLayout {
                spacing: 10
                LineIcon { name: "layers"; ink: appearance.primaryForeground }
                Copy {
                    text: family.label("模型族详情")
                    font.pixelSize: Math.round(17 * appearance.fontScale)
                    font.weight: Font.DemiBold
                    color: appearance.palette.text
                }
                GlassButton {
                    objectName: "closeModelFamily"
                    text: "关闭"; quiet: true; implicitHeight: 34
                    onClicked: family.close()
                }
            }
            ColumnLayout {
                spacing: 5
                Caption {
                    objectName: "modelFamilyName"
                    text: family.info.family || ""
                    color: appearance.palette.text
                    font.pixelSize: Math.round(15 * appearance.fontScale)
                    font.weight: Font.DemiBold
                }
                Copy {
                    objectName: "modelSummary"
                    text: family.detailLine(family.info)
                    color: family.info.incomplete ? appearance.palette.warning : appearance.primaryForeground
                    font.pixelSize: Math.round(13 * appearance.fontScale)
                }
                Caption { text: family.info.path || "" }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Repeater {
                    model: ["引用文件大小", "其中共享", "本次计入合计"]
                    delegate: Rectangle {
                        id: metric
                        required property int index
                        required property string modelData
                        Layout.preferredWidth: 1
                        Layout.fillWidth: true
                        implicitHeight: numbers.implicitHeight + 22
                        radius: 10
                        color: index === 2 ? Qt.alpha(appearance.accentColor, 0.12) : Qt.alpha(appearance.palette.overlay, 0.055)
                        border.color: index === 2 ? Qt.alpha(appearance.accentColor, 0.35) : Qt.alpha(appearance.palette.overlay, 0.08)
                        ColumnLayout {
                            id: numbers
                            anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: 14
                            spacing: 4
                            Copy { text: family.label(metric.modelData) }
                            Copy {
                                objectName: "modelMetric" + metric.index
                                text: [family.info.size, family.info.shareSize, family.info.addedSize][metric.index] || "—"
                                color: metric.index === 2 ? appearance.primaryForeground : appearance.palette.text
                                font.pixelSize: Math.round(18 * appearance.fontScale)
                                font.weight: Font.DemiBold
                            }
                        }
                    }
                }
            }
            Copy {
                text: family.label("同一文件只计入首个扫描到的模型族。文件长度合计不代表可释放空间。")
            }
            RowLayout {
                Copy {
                    text: family.label("文件与引用")
                    color: appearance.palette.text
                    font.weight: Font.DemiBold
                    font.pixelSize: Math.round(13 * appearance.fontScale)
                }
                Text {
                    objectName: "modelMemberCount"
                    text: family.label("显示 %1 / %2").arg(family.info.members?.length || 0).arg(family.info.files || 0)
                    font.pixelSize: Math.round(12 * appearance.fontScale)
                    color: appearance.palette.muted
                }
            }
            ListView {
                id: files
                objectName: "modelMemberList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 44
                clip: true
                spacing: 3
                model: family.info.members || []
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: part
                    required property var modelData
                    required property int index
                    width: files.width - 12
                    height: Math.round(36 * appearance.fontScale)
                    radius: 7
                    color: Qt.alpha(appearance.palette.overlay, over.hovered ? 0.1 : (index % 2 ? 0.018 : 0.05))
                    Behavior on color { ColorAnimation { duration: Math.round(135 * appearance.motionScale) } }
                    HoverHandler { id: over }
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                        spacing: 12
                        Caption {
                            text: part.modelData.name
                            color: appearance.palette.text
                        }
                        Text {
                            objectName: "modelReferences" + part.index
                            text: part.modelData.shared
                                ? family.label("引用或链接 ≥ %1").arg(part.modelData.references)
                                : family.label("未发现共享")
                            color: part.modelData.shared ? appearance.primaryForeground : appearance.palette.muted
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                        }
                        Text {
                            Layout.preferredWidth: Math.round(100 * appearance.fontScale)
                            horizontalAlignment: Text.AlignRight
                            text: part.modelData.size
                            color: appearance.palette.text
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                        }
                    }
                }
            }
            Copy {
                objectName: "modelProtection"
                text: (family.info.incomplete ? family.label("部分结果") + "  ·  " : "")
                    + appearance.localizedSpace(family.info.reason || "", appearance.language)
                color: family.info.incomplete ? appearance.palette.warning : appearance.palette.muted
            }
        }
    }
}
