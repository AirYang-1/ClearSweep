import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "lockReviewPage"
    spacing: 10
    readonly property var review: backend.lockReview
    readonly property string checkedPath: review.path
    readonly property bool matched: pathInput.text.trim().replace(/^"+|"+$/g, "") === checkedPath
    readonly property var retry: matched ? review.retryResult : ({})
    function label(text) { return appearance.localized(text || "", appearance.language) }
    function status(text) { return appearance.localizedReview(text || "", appearance.language) }
    Connections {
        target: backend
        function onPathRefreshRequested() {
            if (page.retry.state)
                page.review.reviewRetry(pathInput.text)
            else
                page.review.query(pathInput.text)
        }
    }

    component Caption: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
    }

    component Heading: Caption {
        color: appearance.palette.text
        font.pixelSize: Math.round(14 * appearance.fontScale)
        font.weight: Font.DemiBold
    }

    RowLayout {
        Layout.fillWidth: true; spacing: 7
        Heading { text: page.label("占用与重试"); font.pixelSize: Math.round(21 * appearance.fontScale); Layout.fillWidth: true }
        GlassButton {
            objectName: "lockReviewBack"; text: "返回"; quiet: true; implicitHeight: 34
            enabled: !backend.busy; onClicked: backend.closeLocks()
        }
        GlassButton {
            objectName: "saveLockReport"; text: "加入操作报告"; iconName: "file"; implicitHeight: 34
            enabled: page.matched && page.review.canSave && !backend.busy; onClicked: page.review.save()
        }
    }

    GlassPanel {
        Layout.fillWidth: true; implicitHeight: controls.implicitHeight + 24
        ColumnLayout {
            id: controls
            anchors.fill: parent; anchors.margins: 12; spacing: 8
            Heading {
                Layout.fillWidth: true; visible: !!page.review.contextName; elide: Text.ElideRight
                text: page.review.contextName
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                TextField {
                    id: pathInput
                    objectName: "lockPathInput"
                    text: page.checkedPath
                    Layout.fillWidth: true; Layout.minimumWidth: 120; implicitHeight: 36
                    placeholderText: page.label("输入被占用文件的完整路径")
                    Accessible.name: placeholderText
                    color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
                    selectByMouse: true; enabled: !backend.busy
                    onAccepted: page.review.query(text)
                    background: Rectangle {
                        radius: 8; color: Qt.alpha(appearance.palette.overlay, .066)
                        border.color: pathInput.activeFocus ? appearance.accentColor : Qt.alpha(appearance.palette.overlay, .18)
                    }
                }
                GlassButton {
                    objectName: "lockChooseFile"; text: "选择文件…"; iconName: "file"; quiet: true; implicitHeight: 36
                    enabled: !backend.busy; onClicked: page.review.chooseFile()
                }
                GlassButton {
                    objectName: "queryFileLock"; text: "查询占用"; iconName: "search"; primary: true; implicitHeight: 36
                    enabled: !backend.busy && !!pathInput.text.trim(); onClicked: page.review.query(pathInput.text)
                }
            }
            GridLayout {
                Layout.fillWidth: true; visible: page.review.canReviewRetry
                columns: width < 690 * appearance.fontScale ? 2 : 3
                columnSpacing: 6; rowSpacing: 6
                Caption {
                    objectName: "retryStatus"
                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                    Layout.columnSpan: parent.columns === 2 ? 2 : 1
                    color: ["blocked", "restart", "occupied"].includes(page.retry.state) ? appearance.palette.warning : appearance.palette.muted
                    text: page.status(page.retry.message || "可用原卸载文件复核。若已知被占用文件，也可指定该文件。")
                }
                GlassButton {
                    objectName: "checkUninstallRetry"; text: "复核卸载条件"; iconName: "refresh"; implicitHeight: 34
                    enabled: !backend.busy; onClicked: page.review.reviewRetry(pathInput.text)
                }
                GlassButton {
                    objectName: "confirmedUninstallRetry"; text: "重试卸载…"; iconName: "trash"; primary: true; implicitHeight: 34
                    visible: page.retry.state === "ready"; enabled: !backend.busy; onClicked: page.review.retry()
                }
                GlassButton {
                    text: "查看历史残留"; iconName: "layers"; quiet: true; implicitHeight: 34
                    visible: page.retry.state === "gone"; enabled: !backend.busy; onClicked: backend.openMaintenance(0)
                }
            }
        }
    }

    GlassPanel {
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 12; spacing: 8
            Heading { text: page.label("Windows 报告的占用进程"); Layout.fillWidth: true }
            Caption {
                objectName: "fileLockFeedback"
                text: backend.busy ? page.label("正在向 Windows 核对…") : !page.matched ? page.label("路径已编辑，请重新查询。") :
                      page.retry.message === page.review.feedback ? "" : page.status(page.review.feedback)
                Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap; visible: !!text
            }
            ListView {
                id: owners
                objectName: "fileLockOwners"
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; spacing: 5; boundsBehavior: Flickable.StopAtBounds
                model: page.matched ? page.review.rows : []
                ScrollBar.vertical: ScrollBar {}
                delegate: GlassPanel {
                    id: owner
                    required property var modelData
                    required property int index
                    width: owners.width - 7; height: Math.round(65 * appearance.fontScale); radius: 8
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 9; spacing: 9
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                            Heading {
                                text: owner.modelData.name + " · PID " + owner.modelData.pid
                                Layout.fillWidth: true; elide: Text.ElideMiddle
                                HoverHandler {id: nameHover}
                                DarkTip {visible: nameHover.hovered && parent.truncated; text: parent.text}
                            }
                            Caption {
                                text: [page.label(owner.modelData.kind), owner.modelData.image].filter(Boolean).join(" · ")
                                Layout.fillWidth: true; elide: Text.ElideMiddle
                                HoverHandler {id: detailHover}
                                DarkTip {visible: detailHover.hovered && parent.truncated; text: parent.text}
                            }
                        }
                        GlassButton {
                            objectName: "requestLockClose-" + owner.index
                            text: "请求关闭…"; quiet: true; implicitHeight: 35; visible: owner.modelData.canClose
                            enabled: !backend.busy; onClicked: page.review.release(owner.index,false)
                        }
                        GlassButton {
                            objectName: "requestLockEnd-" + owner.index
                            text: "结束进程…"; implicitHeight: 35; visible: owner.modelData.canEnd
                            enabled: !backend.busy; onClicked: page.review.release(owner.index,true)
                        }
                    }
                }
                Caption {
                    anchors.centerIn: parent; width: parent.width - 16; wrapMode: Text.Wrap
                    visible: !owners.count && !backend.busy && (!pathInput.text.trim() || !!page.retry.message)
                    horizontalAlignment: Text.AlignHCenter
                    text: page.label(pathInput.text.trim() ? "点击「查询占用」查看该文件的占用进程。" : "选择一个具体文件后查询。")
                }
            }
        }
    }
}
