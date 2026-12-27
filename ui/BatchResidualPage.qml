import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "batchResidualPage"
    spacing: 10
    readonly property var review: backend.batchResiduals
    property bool showShared: false
    property string pathKey: ""
    readonly property var pickedPath: review.shared.find(row => row.key === pathKey) || review.shared[0] || ({})
    readonly property var pickedApp: review.groups.find(row => row.id === review.activeId) || ({})
    function label(value) { return appearance.localized(value || "", appearance.language) }
    function evidence(value) { return appearance.localizedReview(value || "", appearance.language) }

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
        Layout.fillWidth: true
        spacing: 8
        Heading {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            text: appearance.localized("批量残留审阅", appearance.language)
            font.pixelSize: Math.round(17 * appearance.fontScale)
            elide: Text.ElideRight
        }
        GlassButton {
            objectName: "batchResidualBack"
            text: "返回队列"; quiet: true; implicitHeight: 34
            onClicked: backend.openUninstallQueue()
        }
        GlassButton {
            objectName: "batchResidualScan"
            text: page.label("扫描 %1 个软件").arg(backend.uninstallQueue.reviewableCount)
            iconName: "search"; primary: true; implicitHeight: 34
            enabled: backend.uninstallQueue.reviewableCount > 0 && !backend.uninstallQueue.running && !backend.busy
            onClicked: page.review.scan()
        }
    }

    GlassTabBar {
        Layout.fillWidth: true
        spacing: 6
        GlassButton {
            objectName: "batchResidualAppsTab"
            text: "按软件"; iconName: "apps"; selected: !page.showShared
            quiet: true; selectionRail: true; implicitHeight: 34
            onClicked: page.showShared = false
        }
        GlassButton {
            objectName: "batchResidualSharedTab"
            text: page.label("共享路径") + " · " + page.review.shared.length; iconName: "layers"; selected: page.showShared
            quiet: true; selectionRail: true; implicitHeight: 34
            onClicked: page.showShared = true
        }
        Item { Layout.fillWidth: true }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 10
        transform: MotionOffset { id: viewMotion; distance: 7 }

        GlassPanel {
            Layout.preferredWidth: Math.min(260, Math.max(176, page.width * .28))
            Layout.fillHeight: true
            ListView {
                id: groups
                objectName: "batchResidualGroups"
                anchors.fill: parent; anchors.margins: 8
                boundsBehavior: Flickable.StopAtBounds; clip: true; spacing: 5
                ScrollBar.vertical: ScrollBar {}
                model: page.showShared ? page.review.shared : page.review.groups
                delegate: Item {
                    id: choiceRow
                    required property var modelData
                    readonly property bool isPath: !!modelData.owners
                    width: groups.width - 8; height: 42
                    SelectionRow {
                        objectName: choice.objectName + "Selection"
                        anchors.fill: parent
                        cornerRadius: choice.cornerRadius
                        visible: choice.selected
                    }
                    GlassButton {
                        id: choice
                        readonly property var row: choiceRow.modelData
                        objectName: (choiceRow.isPath ? "batchPath-" : "batchApp-") + (row.key || row.id)
                        x: 9; width: parent.width - x; height: parent.height
                        text: choiceLabel.elidedText
                        translateLabel: false
                        iconName: choiceRow.isPath ? (row.kind === "文件夹" ? "folder" : "file") : "apps"
                        alignLeft: true; quiet: true; selectionRail: true
                        selected: choiceRow.isPath ? page.pickedPath.key === row.key : page.review.activeId === row.id
                        Accessible.name: row.path || row.name || ""
                        onClicked: {
                            if (choiceRow.isPath)
                                page.pathKey = row.key
                            else
                                page.review.select(row.id)
                        }
                        TextMetrics {
                            id: choiceLabel
                            text: choiceRow.isPath
                                  ? choice.row.path.replace(/\\$/, "").split("\\").pop() + " · " + choice.row.owners.length
                                  : choice.row.name + " · " + choice.row.count
                            font.family: "Microsoft YaHei UI"
                            font.pixelSize: Math.round(13 * appearance.fontScale)
                            elide: Qt.ElideMiddle
                            elideWidth: Math.max(0, choice.width - 57)
                        }
                        DarkTip {
                            visible: choice.hovered
                            text: choice.row.path || [choice.row.name, choice.row.version].filter(Boolean).join(" · ")
                        }
                    }
                }
                Caption {
                    anchors.centerIn: parent; width: parent.width - 16
                    visible: groups.count === 0
                    text: appearance.localized(page.showShared ? "暂无共享路径" : "暂无软件残留结果", appearance.language)
                    horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                }
            }
        }

        GlassPanel {
            Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 8
                Heading {
                    objectName: "batchResidualFocusTitle"
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    text: page.showShared ? (page.pickedPath.path || page.label("共享路径"))
                          : ([page.pickedApp.name, page.pickedApp.version].filter(Boolean).join(" · ") || page.label("按软件审阅"))
                    elide: Text.ElideMiddle
                    HoverHandler { id: headingHover }
                    DarkTip { visible: headingHover.hovered && !!page.pickedPath.path && page.showShared; text: page.pickedPath.path || "" }
                }
                Caption {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                    text: page.showShared
                          ? (page.pickedPath.path ? page.label(page.pickedPath.kind) + " · " + page.label("关联 %1 个软件").arg(page.pickedPath.owners.length)
                                                 : page.label("在这里核对多个软件共用的目录和子目录。"))
                          : (page.pickedApp.id ? page.label(page.pickedApp.state) + " · " +
                                (page.pickedApp.state === "读取失败" ? page.pickedApp.detail : page.evidence(page.pickedApp.detail))
                                               : page.label("扫描队列中已卸载的软件，查看各自的残留候选。"))
                }
                ListView {
                    id: details
                    objectName: "batchResidualRows"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    boundsBehavior: Flickable.StopAtBounds; clip: true; spacing: 5
                    ScrollBar.vertical: ScrollBar {}
                    model: page.showShared ? (page.pickedPath.owners || []) : page.review.rows
                    delegate: GlassPanel {
                        id: evidenceCard
                        required property var modelData
                        required property int index
                        width: details.width - 8; height: Math.max(62, contents.implicitHeight + 18); radius: 8
                        RowLayout {
                            id: contents
                            anchors.fill: parent; anchors.margins: 9; spacing: 8
                            GlassCheckBox {
                                objectName: "batchResidualCheck-" + evidenceCard.index
                                visible: !page.showShared && evidenceCard.modelData.kind === "文件夹"
                                enabled: visible && !!evidenceCard.modelData.canClean && !backend.busy
                                checked: !!evidenceCard.modelData.selected
                                Accessible.name: evidenceCard.modelData.path || ""
                                onClicked: page.review.toggle(evidenceCard.index, checked)
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                                Heading {
                                    Layout.fillWidth: true; Layout.minimumWidth: 0
                                    text: page.showShared ? [evidenceCard.modelData.name, evidenceCard.modelData.version].filter(Boolean).join(" · ")
                                                          : (evidenceCard.modelData.path || "")
                                    elide: Text.ElideMiddle
                                    HoverHandler { id: pathHover }
                                    DarkTip { visible: pathHover.hovered && !page.showShared; text: evidenceCard.modelData.path || "" }
                                }
                                Caption {
                                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                                    visible: !page.showShared
                                    text: [page.label(evidenceCard.modelData.included ? "随父目录处理" : evidenceCard.modelData.kind), evidenceCard.modelData.size,
                                           page.evidence(evidenceCard.modelData.evidence)].filter(Boolean).join(" · ")
                                }
                                Repeater {
                                    model: page.showShared ? (evidenceCard.modelData.entries || []) : []
                                    delegate: Caption {
                                        required property var modelData
                                        Layout.fillWidth: true; Layout.minimumWidth: 0
                                        wrapMode: Text.Wrap
                                        text: [page.label(modelData.nested ? "子目录" : modelData.kind) + " · " + modelData.path,
                                               page.evidence(modelData.evidence), page.evidence(modelData.risk)].filter(Boolean).join("\n")
                                    }
                                }
                                Caption {
                                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                                    visible: !page.showShared && !!evidenceCard.modelData.risk
                                    text: page.evidence(evidenceCard.modelData.risk)
                                }
                            }
                            GlassButton {
                                objectName:"batchExplain-"+evidenceCard.index
                                visible:!page.showShared; enabled:!backend.busy
                                iconName:"info";quiet:true;implicitWidth:32;implicitHeight:32
                                Accessible.name:page.label("解释此项")
                                DarkTip {visible:parent.hovered;text:page.label("解释此项")}
                                onClicked:backend.explainScanItem("batch",evidenceCard.index,evidenceCard.modelData.path)
                            }
                            GlassButton {
                                objectName: "batchOwner-" + (evidenceCard.modelData.id || "")
                                visible: page.showShared
                                text: "查看该软件"; quiet: true; implicitHeight: 32
                                onClicked: {
                                    page.review.select(evidenceCard.modelData.id)
                                    page.showShared = false
                                }
                            }
                        }
                    }
                    Caption {
                        anchors.centerIn: parent; width: parent.width - 16
                        visible: details.count === 0
                        text: appearance.localized(backend.busy ? "正在核对关联残留…"
                              : page.showShared ? "共享结果会归并为一条路径"
                              : page.pickedApp.id ? "此组暂无残留候选" : "点击上方扫描开始", appearance.language)
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: !page.showShared && !!page.pickedApp.id
                    Caption {
                        Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight
                        text: page.label("已选 %1 个目录").arg(page.pickedApp.selection || 0)
                    }
                    GlassButton {
                        objectName: "batchResidualOpenReview"
                        text: "打开单项审阅"; iconName: "external"; primary: true; implicitHeight: 34
                        enabled: !backend.busy && !backend.uninstallQueue.running
                        onClicked: page.review.openReview()
                    }
                }
            }
        }
    }
    onShowSharedChanged: {
        groups.positionViewAtBeginning()
        details.positionViewAtBeginning()
        viewMotion.play(showShared ? 1 : -1)
    }
    onPickedPathChanged: if (showShared && details) details.positionViewAtBeginning()
    Connections {
        target: page.review
        property string previousApp: ""
        function onChanged() {
            if (!page.showShared && previousApp !== page.review.activeId)
                details.positionViewAtBeginning()
            previousApp = page.review.activeId
        }
    }
}
