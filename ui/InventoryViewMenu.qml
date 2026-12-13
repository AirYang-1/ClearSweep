import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassButton {
    id: viewButton
    objectName: "appViewMenu"
    readonly property bool editing: groupDialog.visible
    text: appearance.localized("视图", appearance.language)
    iconName: "settings"
    quiet: true
    implicitHeight: 34
    selected: viewPopup.opened
    enabled: !backend.busy && !backend.uninstallQueue.selecting
    onClicked: viewPopup.open()

    component ViewCheckBox: GlassCheckBox {
        id: option
        spacing: 8
        leftPadding: 6
        implicitHeight: Math.round(33 * appearance.fontScale)
        contentItem: Text {
            text: option.text
            leftPadding: option.indicator.width + option.spacing
            color: appearance.palette.text
            font.pixelSize: Math.round(13 * appearance.fontScale)
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 7
            color: option.hovered || option.visualFocus ? Qt.alpha(appearance.palette.overlay, .09) : "transparent"
            Behavior on color {
                enabled: appearance.motionScale > 0
                ColorAnimation { duration: Math.round(135 * appearance.motionScale) }
            }
        }
    }

    GlassPopup {
        id: viewPopup
        width: 344
        x: viewButton.width - width
        y: viewButton.height + 5
        focus: true
        padding: 12
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onClosed: if (!viewButton.editing && viewButton.visible && viewButton.enabled) viewButton.forceActiveFocus(Qt.PopupFocusReason)
        contentItem: ColumnLayout {
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: appearance.localized("显示列", appearance.language)
                    color: appearance.palette.text
                    font.pixelSize: Math.round(14 * appearance.fontScale)
                    font.weight: Font.DemiBold
                }
                GlassButton {
                    objectName: "resetAppColumns"
                    text: appearance.localized("恢复默认列", appearance.language)
                    implicitHeight: 31
                    quiet: true
                    onClicked: backend.resetAppColumns()
                }
            }
            GridLayout {
                columns: 2
                Layout.fillWidth: true
                columnSpacing: 8
                rowSpacing: 2
                Repeater {
                    model: [{key:"publisher", title:"发布者"}, {key:"size", title:"占用空间"},
                            {key:"date", title:"安装 / 维护日期"}, {key:"version", title:"版本"}]
                    delegate: ViewCheckBox {
                        required property var modelData
                        objectName: "appColumn_" + modelData.key
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        text: appearance.localized(modelData.title, appearance.language)
                        checked: backend.appColumns.indexOf(modelData.key) >= 0
                        onClicked: backend.setAppColumn(modelData.key, checked)
                        DarkTip { visible: parent.hovered; text: parent.text }
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: appearance.palette.line }
            ViewCheckBox {
                objectName: "toggleAppGroups"
                Layout.fillWidth: true
                text: appearance.localized("按自定义分组显示", appearance.language)
                checked: backend.appGroupsVisible
                onClicked: backend.setAppGroupsVisible(checked)
            }
            GlassButton {
                objectName: "assignAppGroup"
                Layout.fillWidth: true
                text: appearance.localized(backend.selectedAppGroup ? "更改所选软件的分组…" : "将所选软件分组…", appearance.language)
                alignLeft: true
                quiet: true
                implicitHeight: 34
                enabled: backend.selected.category === "apps"
                onClicked: {
                    groupDialog.targetId = backend.selected.id
                    groupDialog.targetName = backend.selected.name
                    groupDialog.initialGroup = backend.selectedAppGroup
                    groupName.text = groupDialog.initialGroup
                    viewPopup.close()
                    groupDialog.open()
                }
            }
            GlassButton {
                objectName: "changeAppListingVisibility"
                Layout.fillWidth: true
                text: appearance.localized(backend.selected.listingHidden ? "恢复清单显示" : "隐藏所选清单条目…", appearance.language)
                alignLeft: true
                quiet: true
                implicitHeight: 34
                enabled: backend.selected.listingHidden === true || backend.canHideSelectedApp
                onClicked: {
                    viewPopup.close()
                    if (backend.selected.listingHidden) backend.showSelectedListing()
                    else backend.hideSelectedListing()
                }
            }
        }
    }

    GlassDialog {
        id: groupDialog
        objectName: "appGroupDialog"
        property string targetId: ""
        property string targetName: ""
        property string initialGroup: ""
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 442
        modal: true
        focus: true
        padding: 18
        closePolicy: Popup.CloseOnEscape
        onOpened: { groupChoices.currentIndex = -1; groupName.forceActiveFocus(); groupName.selectAll() }
        onClosed: if (viewButton.visible && viewButton.enabled) viewButton.forceActiveFocus(Qt.PopupFocusReason)
        function save(name) { if (backend.setAppGroup(targetId, name)) close() }
        contentItem: ColumnLayout {
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: appearance.localized("软件分组", appearance.language)
                color: appearance.palette.text
                font.weight: Font.DemiBold
                font.pixelSize: Math.round(18 * appearance.fontScale)
            }
            Text {
                Layout.fillWidth: true
                text: groupDialog.targetName
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: appearance.palette.muted
                font.pixelSize: Math.round(13 * appearance.fontScale)
            }
            TextField {
                id: groupName
                objectName: "appGroupName"
                Layout.fillWidth: true
                implicitHeight: 38
                maximumLength: 40
                placeholderText: appearance.localized("输入分组名称", appearance.language)
                Accessible.name: placeholderText
                selectByMouse: true
                color: appearance.palette.text
                placeholderTextColor: appearance.palette.muted
                background: Rectangle {
                    radius: 8
                    color: Qt.alpha(appearance.palette.overlay, .085)
                    border.color: groupName.activeFocus ? appearance.palette.focus : appearance.palette.line
                }
                onAccepted: if (text.trim()) groupDialog.save(text)
            }
            ComboBox {
                id: groupChoices
                objectName: "appGroupChoices"
                visible: count > 0
                Layout.fillWidth: true
                implicitHeight: 34
                model: backend.appGroupNames
                currentIndex: -1
                Accessible.name: appearance.localized("使用已有分组", appearance.language)
                contentItem: Text {
                    text: appearance.localized("使用已有分组", appearance.language)
                    verticalAlignment: Text.AlignVCenter
                    leftPadding: 10
                    color: appearance.palette.text
                }
                background: Rectangle { radius: 8; color: Qt.alpha(appearance.palette.overlay, .06); border.color: appearance.palette.line }
                indicator: LineIcon { name:"chevron"; width:14; height:14; x:groupChoices.width-22; anchors.verticalCenter:parent.verticalCenter; ink:appearance.palette.muted }
                delegate: GlassMenuItem {
                    required property string modelData
                    required property int index
                    width: groupChoices.width - 10
                    translateLabel: false
                    text: modelData
                    highlighted: groupChoices.highlightedIndex === index
                }
                popup: GlassPopup {
                    y: groupChoices.height + 5
                    width: groupChoices.width
                    padding: 5
                    implicitHeight: Math.min(contentItem.implicitHeight + 10, 220)
                    contentItem: ListView { clip:true; implicitHeight:contentHeight; model:groupChoices.delegateModel; currentIndex:groupChoices.highlightedIndex }
                }
                onActivated: index => {
                    groupName.text = backend.appGroupNames[index] || ""
                    groupName.forceActiveFocus()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                GlassButton {
                    objectName: "removeAppGroup"
                    visible: !!groupDialog.initialGroup
                    text: appearance.localized("取消分组", appearance.language)
                    quiet: true
                    onClicked: groupDialog.save("")
                }
                Item { Layout.fillWidth: true }
                GlassButton { text:appearance.localized("取消", appearance.language); quiet:true; onClicked:groupDialog.close() }
                GlassButton {
                    objectName: "saveAppGroup"
                    text: appearance.localized("保存分组", appearance.language)
                    primary: true
                    enabled: !!groupName.text.trim()
                    onClicked: groupDialog.save(groupName.text)
                }
            }
        }
    }
}
