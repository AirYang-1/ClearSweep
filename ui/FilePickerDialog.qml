import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Qt.labs.folderlistmodel

GlassDialog {
    id: dialog
    objectName: "clearSweepFilePicker"
    required property var picker
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(790, parent.width - 44)
    height: Math.min(555, parent.height - 44)
    padding: 18
    modal: true
    closePolicy: Popup.CloseOnEscape
    onOpened: {
        address.text = picker.folder
        filename.text = picker.filename
        if (picker.mode === "save") {
            filename.forceActiveFocus()
            filename.selectAll()
        } else entries.forceActiveFocus()
    }
    onClosed: if (picker.active) picker.cancel()
    Component.onCompleted: if (picker.active) open()

    Connections {
        target: dialog.picker
        function onRequested() { dialog.open() }
        function onChanged() {
            if (!dialog.picker.active && dialog.visible) dialog.close()
        }
    }

    Overlay.modal: Rectangle {
        radius: 22
        color: "#A5080710"
        antialiasing: true
    }
    component PickerField: TextField {
        color: appearance.palette.text
        placeholderTextColor: appearance.palette.muted
        selectByMouse: true
        leftPadding: 12
        rightPadding: 12
        implicitHeight: 37
        background: Rectangle {
            radius: 9
            color: appearance.palette.background
            border.color: parent.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.196)
        }
    }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Text {
                text: appearance.localized(dialog.picker.title, appearance.language)
                color: appearance.palette.text
                font.pixelSize: Math.round(20 * appearance.fontScale)
                font.weight: Font.DemiBold
            }
            Item { Layout.fillWidth: true }
            GlassButton {
                text: appearance.localized("关闭", appearance.language)
                iconName: "close"
                quiet: true
                implicitHeight: 34
                onClicked: dialog.picker.cancel()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            GlassButton {
                text: appearance.localized("上一级", appearance.language)
                implicitHeight: 37
                enabled: dialog.picker.canGoUp
                onClicked: dialog.picker.up()
            }
            PickerField {
                id: address
                objectName: "pickerAddress"
                Layout.fillWidth: true
                placeholderText: appearance.localized("输入完整目录路径", appearance.language)
                onAccepted: dialog.picker.browse(text)
            }
            GlassButton {
                text: appearance.localized("前往", appearance.language)
                implicitHeight: 37
                onClicked: dialog.picker.browse(address.text)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            GlassPanel {
                Layout.preferredWidth: 138
                Layout.fillHeight: true
                ListView {
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    spacing: 3
                    model: dialog.picker.shortcuts
                    ScrollBar.vertical: ScrollBar {}
                    delegate: GlassButton {
                        required property var modelData
                        width: ListView.view.width
                        implicitHeight: 34
                        text: modelData.label
                        iconName: modelData.label.endsWith(":") ? "disk" : "folder"
                        alignLeft: true
                        quiet: true
                        onClicked: dialog.picker.browse(modelData.path)
                    }
                }
            }
            GlassPanel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                ListView {
                    id: entries
                    objectName: "pickerEntries"
                    anchors.fill: parent
                    anchors.margins: 6
                    clip: true
                    spacing: 2
                    keyNavigationEnabled: true
                    ScrollBar.vertical: ScrollBar {}
                    model: FolderListModel {
                        id: directory
                        folder: dialog.picker.folderUrl
                        showDirs: true
                        showDirsFirst: true
                        showFiles: dialog.picker.mode !== "folder"
                        nameFilters: dialog.picker.nameFilters
                        onFolderChanged: {
                            address.text = dialog.picker.folder
                            entries.positionViewAtBeginning()
                            entries.currentIndex = -1
                            if (dialog.picker.mode === "open") filename.text = ""
                        }
                    }
                    delegate: ItemDelegate {
                        id: entry
                        required property string fileName
                        required property string filePath
                        required property bool fileIsDir
                        required property int index
                        width: ListView.view.width - 4
                        height: 35
                        background: Rectangle {
                            radius: 8
                            color: entry.hovered || entries.currentIndex === entry.index ? Qt.alpha(appearance.palette.overlay, 0.098) : "transparent"
                        }
                        contentItem: RowLayout {
                            LineIcon {
                                name: entry.fileIsDir ? "folder" : "file"
                                ink: appearance.primaryForeground
                                Layout.preferredWidth: 17
                                Layout.preferredHeight: 17
                            }
                            Text {
                                Layout.fillWidth: true
                                text: entry.fileName
                                color: appearance.palette.text
                                elide: Text.ElideRight
                                textFormat: Text.PlainText
                            }
                        }
                        onClicked: {
                            if (fileIsDir) dialog.picker.browse(filePath)
                            else {
                                entries.currentIndex = index
                                dialog.picker.resetOverwrite()
                                filename.text = fileName
                            }
                        }
                    }
                    Keys.onReturnPressed: if (currentItem) currentItem.clicked()
                }
                Text {
                    anchors.centerIn: parent
                    visible: directory.count === 0
                    text: appearance.localized(directory.status === FolderListModel.Loading ? "正在读取目录…" : "没有可显示的项目", appearance.language)
                    color: appearance.palette.muted
                }
            }
        }
        PickerField {
            id: filename
            objectName: "pickerFilename"
            visible: dialog.picker.mode !== "folder"
            Layout.fillWidth: true
            placeholderText: appearance.localized("文件名", appearance.language)
            onTextEdited: dialog.picker.resetOverwrite()
            onAccepted: dialog.picker.accept(text)
        }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                objectName: "pickerNotice"
                text: appearance.localizedReview(dialog.picker.notice, appearance.language)
                color: appearance.palette.warning
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
            }
            GlassButton { text: appearance.localized("取消", appearance.language); onClicked: dialog.picker.cancel() }
            GlassButton {
                objectName: "pickerAccept"
                primary: true
                text: dialog.picker.overwriting ? "替换文件" :
                    dialog.picker.mode === "folder" ? "选择此目录" :
                    dialog.picker.mode === "save" ? "保存" : "打开"
                onClicked: dialog.picker.accept(filename.text)
            }
        }
    }
}
