import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "desktopCleanupPage"
    spacing: 10
    Component.onCompleted: backend.refreshRecycleBins()

    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: appearance.localized("回收站占用", appearance.language)
            font.pixelSize: Math.round(17 * appearance.fontScale)
            font.weight: Font.DemiBold
            color: appearance.palette.text
        }
        GlassButton {
            objectName: "desktopCleanupOpenBin"
            text: appearance.localized("打开回收站", appearance.language)
            iconName: "folder"; quiet: true
            enabled: !backend.busy
            onClicked: backend.openRecycleBin()
        }
        GlassButton {
            objectName: "desktopCleanupReadBins"
            text: appearance.localized("读取占用", appearance.language)
            iconName: "refresh"
            enabled: !backend.busy
            onClicked: backend.refreshRecycleBins()
        }
    }
    Text {
        Layout.fillWidth: true
        objectName: "desktopCleanupStatus"
        text: appearance.localizedSpace(backend.recycleBinStatus || "按磁盘查看当前 Windows 账户的回收站。", appearance.language)
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: appearance.palette.muted
    }
    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 90
        ListView {
            id: disks
            objectName: "desktopCleanupBins"
            anchors.fill: parent
            anchors.margins: 8
            model: backend.recycleBinRows
            clip: true
            spacing: 4
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property var modelData
                width: disks.width - 8
                height: Math.max(62, binRow.implicitHeight + 16)
                radius: 9
                color: Qt.alpha(appearance.palette.overlay, 0.047)
                RowLayout {
                    id: binRow
                    anchors.fill: parent
                    anchors.margins: 8
                    anchors.leftMargin: 12
                    spacing: 12
                    LineIcon {
                        name: "disk"
                        Layout.preferredWidth: 18
                        Layout.preferredHeight: 18
                        ink: appearance.palette.muted
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 3
                        Text {
                            text: row.modelData.root
                            color: appearance.palette.text
                            font.pixelSize: Math.round(14 * appearance.fontScale)
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            text: row.modelData.detail ? appearance.localizedSpace(row.modelData.detail, appearance.language)
                                : row.modelData.count ? appearance.localized("%1 项", appearance.language).arg(row.modelData.count)
                                : appearance.localized("回收站为空", appearance.language)
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                        }
                    }
                    Text {
                        text: row.modelData.size || "—"
                        font.pixelSize: Math.round(13 * appearance.fontScale)
                        color: appearance.palette.text
                    }
                    GlassButton {
                        objectName: "desktopCleanupEmptyBin"
                        text: appearance.localized("清空此盘…", appearance.language)
                        quiet: true
                        enabled: row.modelData.canEmpty && !backend.busy
                        Accessible.name: text + " " + row.modelData.root
                        onClicked: backend.confirmEmptyRecycleBin(row.modelData.root)
                    }
                }
            }
            Text {
                anchors.centerIn: parent
                width: parent.width - 20
                visible: !disks.count
                text: appearance.localized(backend.busy ? "正在读取可用磁盘…" : "暂无磁盘结果", appearance.language)
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: appearance.palette.muted
            }
        }
    }
    GlassPanel {
        Layout.fillWidth: true
        implicitHeight: clipboardRow.implicitHeight + 24
        RowLayout {
            id: clipboardRow
            anchors.fill: parent
            anchors.margins: 12
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 4
                Text {
                    text: appearance.localized("当前剪贴板", appearance.language)
                    color: appearance.palette.text
                    font.pixelSize: Math.round(14 * appearance.fontScale)
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    objectName: "desktopClipboardStatus"
                    text: appearance.localizedSpace(backend.clipboardCleanupStatus || "清除当前复制的内容。剪贴板历史可用 Win+V 管理。", appearance.language)
                    color: appearance.palette.muted
                    font.pixelSize: Math.round(12 * appearance.fontScale)
                }
            }
            GlassButton {
                objectName: "desktopCleanupClearClipboard"
                text: appearance.localized("清除当前内容…", appearance.language)
                quiet: true
                enabled: !backend.busy
                onClicked: backend.inspectClipboardForClear()
            }
        }
    }
}
