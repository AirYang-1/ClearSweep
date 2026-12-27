import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "scanExclusionsPage"
    property bool registryMode: false
    spacing: 12
    property bool initialLoadPending: true
    Component.onCompleted: loadWhenIdle()
    Connections { target: backend; function onChanged() { page.loadWhenIdle() } }

    function loadWhenIdle() {
        if (initialLoadPending && !backend.busy) {
            initialLoadPending = false
            backend.reloadExclusions()
        }
    }

    function addRule() {
        if (!backend.busy && input.text.trim())
            backend.addExclusion(registryMode ? "registry" : "path", input.text)
    }

    GlassPanel {
        Layout.fillWidth: true
        implicitHeight: editor.implicitHeight + 32
        ColumnLayout {
            id: editor
            anchors.fill: parent
            anchors.margins: 16
            spacing: 9
            RowLayout {
                Layout.fillWidth: true
                GlassButton {
                    text: "文件与目录"; selected: !page.registryMode; quiet: !selected; implicitHeight: 34
                    onClicked: { if (page.registryMode) input.clear(); page.registryMode = false }
                }
                GlassButton {
                    objectName: "registryRulesTab"
                    text: "注册表"; selected: page.registryMode; quiet: !selected; implicitHeight: 34
                    onClicked: { if (!page.registryMode) input.clear(); page.registryMode = true }
                }
                Item { Layout.fillWidth: true }
                GlassButton {
                    visible: !page.registryMode; enabled: !backend.busy
                    objectName: "chooseExcludedDirectory"; text: "选择目录…"; quiet: true; iconName: "folder"
                    onClicked: backend.chooseExclusionPath(true)
                }
                GlassButton {
                    visible: !page.registryMode; enabled: !backend.busy
                    objectName: "chooseExcludedFile"; text: "选择文件…"; quiet: true; iconName: "file"
                    onClicked: backend.chooseExclusionPath(false)
                }
            }
            RowLayout {
                Layout.fillWidth: true
                TextField {
                    id: input
                    objectName: "exclusionInput"
                    Layout.fillWidth: true
                    implicitHeight: 36
                    enabled: !backend.busy
                    selectByMouse: true
                    placeholderText: appearance.localized(page.registryMode ? "粘贴 HKCU 或 HKLM 开头的完整登记路径" : "输入完整的本机文件或目录路径", appearance.language)
                    color: appearance.palette.text
                    background: Rectangle { radius: 8; color: appearance.palette.background; border.color: input.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.200) }
                    onAccepted: page.addRule()
                }
                GlassButton {
                    objectName: "addExclusionAction"; text: "添加排除"; primary: true
                    enabled: !backend.busy && !!input.text.trim()
                    onClicked: page.addRule()
                }
            }
            Text {
                Layout.fillWidth: true
                text: appearance.localized(page.registryMode ? "登记排除适用于该键及子键，覆盖 32 位和 64 位视图。"
                                        : "目录排除适用于子项。选择实际路径可以保护要保留的文件。", appearance.language)
                color: appearance.palette.muted
                wrapMode: Text.Wrap
                font.pixelSize: Math.round(12 * appearance.fontScale)
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: appearance.localized("排除项", appearance.language) + " · " + backend.exclusionRows.length
            color: appearance.palette.text
            font.pixelSize: Math.round(14 * appearance.fontScale)
            font.weight: Font.DemiBold
        }
        Text {
            Layout.maximumWidth: 340
            text: appearance.localized(backend.exclusionStatus, appearance.language)
            elide: Text.ElideRight
            color: appearance.palette.muted
        }
        GlassButton {
            objectName: "scanRulesImport"
            text: appearance.localized("导入规则…", appearance.language)
            quiet: true; iconName: "file"; implicitHeight: 32; enabled: !backend.busy
            onClicked: backend.chooseExclusionImport()
        }
        GlassButton {
            objectName: "scanRulesExport"
            text: appearance.localized("导出规则…", appearance.language)
            quiet: true; iconName: "download"; implicitHeight: 32; enabled: !backend.busy
            onClicked: backend.chooseExclusionExport()
        }
        GlassButton {
            text: "刷新"; quiet: true; iconName: "refresh"; implicitHeight: 32; enabled: !backend.busy
            onClicked: backend.reloadExclusions()
        }
    }
    Text {
        objectName: "scanRulesTransferStatus"
        Layout.fillWidth: true
        visible: text !== ""
        text: appearance.localizedReview(backend.exclusionTransferStatus, appearance.language)
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
    }
    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: rules
            anchors.fill: parent
            anchors.margins: 8
            model: backend.exclusionRows
            clip: true
            spacing: 4
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property var modelData
                width: ListView.view.width
                height: 62
                radius: 9
                color: hover.hovered ? Qt.alpha(appearance.palette.overlay, 0.078) : Qt.alpha(appearance.palette.overlay, 0.035)
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 12
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Text {
                            Layout.fillWidth: true
                            text: row.modelData.value
                            color: appearance.palette.text
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                        Text {
                            text: appearance.localized(row.modelData.kind === "path" ? "文件与目录" : "注册表", appearance.language)
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                        }
                    }
                    GlassButton {
                        objectName: "removeExclusionAction"
                        text: "移除规则"; quiet: true; implicitHeight: 32; enabled: !backend.busy
                        onClicked: backend.removeExclusion(row.modelData.kind, row.modelData.value)
                    }
                }
                HoverHandler { id: hover }
                DarkTip { visible: hover.hovered; text: row.modelData.value }
            }
            Text {
                anchors.centerIn: parent
                visible: rules.count === 0
                text: appearance.localized(backend.busy ? "正在读取排除项…" : "暂无排除项", appearance.language)
                color: appearance.palette.muted
            }
        }
    }
    Connections {
        target: backend
        function onExclusionAdded() { input.clear() }
    }
}
