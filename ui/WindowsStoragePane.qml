import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "windowsStorageReview"
    spacing: 9
    readonly property var overview: backend.windowsStorage
    readonly property bool narrow: width < 790 * appearance.fontScale
    // The engine returns the same fixed categories on every read. Keep the
    // view model stable so new measurements do not reset focus or scrolling.
    property var categories: []
    readonly property var entries: categories.filter(row => group.currentIndex <= 0 || row.group === group.currentIndex)
    readonly property var chosen: overview.rows?.[entries[list.currentIndex]?.position ?? 0] || ({})
    readonly property bool service: chosen.key === "delivery"
    function label(key) { return appearance.localized(key || "", appearance.language) }
    function selectKind(key) {
        group.currentIndex = 0
        const position = entries.findIndex(row => row.key === key)
        list.currentIndex = Math.max(position, 0)
        list.positionViewAtIndex(list.currentIndex, ListView.Contain)
    }
    Component.onCompleted: {
        group.model = overview.groups || []
        categories = (overview.rows || []).map((row,n) => ({key:row.key, group:row.group, position:n}))
        selectKind(overview.focus)
    }
    Connections {
        target: backend
        function onStorageFocusRequested(key) { page.selectKind(key) }
    }

    component Copy: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        font.pixelSize: Math.round(12 * appearance.fontScale)
        color: appearance.palette.muted
        textFormat: Text.PlainText; wrapMode: Text.Wrap
    }

    RowLayout {
        spacing: 9
        StartupFilter {
            id: group
            objectName: "managedFilter"; itemPrefix: "managedGroup"
            implicitWidth: Math.round((page.narrow ? 151 : 174) * appearance.fontScale)
            onActivated: list.currentIndex = 0
        }
        Copy {
            objectName: "managedCount"
            text: page.overview.scanned ? page.label("已核对") + "  " + page.overview.ready + " / " + (page.overview.rows || []).length
                                        : page.label("只读统计，交由 Windows 处理")
            elide: Text.ElideRight; wrapMode: Text.NoWrap
            HoverHandler { id: countHover }
            DarkTip { visible: countHover.hovered && parent.truncated; text: parent.text }
        }
        GlassButton {
            objectName: "managedSettings"
            iconName: "disk"; text: page.narrow ? "" : "存储设置"
            Accessible.name: page.label("存储设置")
            implicitHeight: 35; sideInset: 10; quiet: true
            enabled: !backend.busy
            onClicked: backend.openSystemTool(1)
            DarkTip { visible: parent.hovered; text: page.label("存储设置") }
        }
        GlassButton {
            objectName: "managedScan"
            text: page.overview.scanned ? "重新扫描" : "扫描系统存储"
            iconName: page.narrow ? "" : "search"; primary: true
            implicitHeight: 35; sideInset: 12; enabled: !backend.busy
            onClicked: backend.scanCaches()
            DarkTip { visible: parent.hovered; text: parent.displayLabel + "  ·  F5" }
        }
    }
    Copy {
        objectName: "managedNotice"
        visible: !!backend.cacheInterruption
        text: appearance.localizedSpace(backend.cacheInterruption || "", appearance.language)
        color: appearance.palette.warning
        maximumLineCount: 2; elide: Text.ElideRight
        HoverHandler { id: noticeHover }
        DarkTip { visible: noticeHover.hovered && parent.truncated; text: parent.text }
    }

    RowLayout {
        Layout.fillWidth: true; Layout.fillHeight: true
        spacing: 12
        GlassPanel {
            Layout.preferredWidth: Math.max(213,Math.round(page.width * .36))
            Layout.fillHeight: true
            SelectionMarker {
                objectName: "managedMarker"
                x: 4
                y: list.currentItem ? list.y + list.currentItem.y - list.contentY + (list.currentItem.height-height)/2 : 0
                visible: !!list.currentItem && y >= list.y && y + height <= list.y + list.height
            }
            ListView {
                id: list
                objectName: "managedRows"
                anchors.fill: parent; anchors.margins: 8; anchors.leftMargin: 13
                clip: true; spacing: 3; boundsBehavior: Flickable.StopAtBounds
                model: page.entries
                keyNavigationEnabled: true; activeFocusOnTab: true
                highlightMoveDuration: Math.round(100 * appearance.motionScale)
                ScrollBar.vertical: ScrollBar { width: 5 }
                delegate: GlassButton {
                    id: item
                    required property var modelData
                    required property int index
                    readonly property var record: page.overview.rows?.[modelData.position] || ({})
                    objectName: "managedRow_" + modelData.key
                    width: Math.max(0,list.width-7); height: Math.ceil(57 * appearance.fontScale)
                    quiet: true; selected: ListView.isCurrentItem
                    focusPolicy: Qt.NoFocus
                    Accessible.name: page.label(record.title) + " · " + page.label(record.status) + " · " + (record.size || "")
                    onClicked: { list.currentIndex = index; list.forceActiveFocus() }
                    ColumnLayout {
                        anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 12
                        anchors.verticalCenter: parent.verticalCenter; spacing: 3
                        Copy {
                            id: name
                            text: page.label(item.record.title)
                            color: item.selected ? appearance.primaryForeground : appearance.palette.text
                            font.pixelSize: Math.round(13 * appearance.fontScale)
                            font.weight: item.selected ? Font.DemiBold : Font.Normal
                            wrapMode: Text.NoWrap; elide: Text.ElideRight
                        }
                        RowLayout {
                            Copy {
                                id: state
                                text: page.label(item.record.status)
                                wrapMode: Text.NoWrap; elide: Text.ElideRight
                                color: item.record.state === "partial" ? appearance.palette.warning : appearance.palette.muted
                            }
                            Copy {
                                text: item.record.size || ""
                                Layout.fillWidth: false
                                visible: !!item.record.measured
                                color: appearance.palette.text
                            }
                        }
                    }
                    DarkTip { visible: item.hovered && (name.truncated || state.truncated); text: item.Accessible.name }
                }
                onCurrentIndexChanged: detail.contentY = 0
            }
        }
        GlassPanel {
            Layout.fillWidth: true; Layout.fillHeight: true
            Flickable {
                id: detail
                objectName: "managedScroll"
                anchors.fill: parent; anchors.margins: 14
                contentWidth: width; contentHeight: info.implicitHeight
                clip: true; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { width: 5 }
                ColumnLayout {
                    id: info
                    width: Math.max(0,detail.width-9)
                    spacing: 9
                    Copy {
                        objectName: "managedLevel"
                        text: page.label(page.chosen.category) + "   /   " + page.label(page.chosen.level)
                        color: page.chosen.group === 4 || page.chosen.key === "previous" ? appearance.palette.warning : appearance.primaryForeground
                    }
                    Copy {
                        objectName: "managedTitle"
                        text: page.label(page.chosen.title)
                        color: appearance.palette.text
                        font.pixelSize: Math.round(17 * appearance.fontScale); font.weight: Font.DemiBold
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: metrics.implicitHeight + 18
                        radius: 10; color: Qt.alpha(appearance.accentColor,.065)
                        RowLayout {
                            id: metrics
                            anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 11
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 10
                            Repeater {
                                model: page.service ? ["服务报告"] : ["文件长度","磁盘占用","文件数"]
                                ColumnLayout {
                                    required property string modelData
                                    required property int index
                                    Layout.fillWidth: true; Layout.preferredWidth: 1
                                    spacing: 3
                                    Copy { text: page.label(parent.modelData) }
                                    Copy {
                                        objectName: "managedAmount" + parent.index
                                        text: parent.index === 0 ? page.chosen.size || "—" : parent.index === 1 ? page.chosen.disk || "—"
                                            : page.chosen.measured ? String(page.chosen.files) : "—"
                                        font.pixelSize: Math.round((page.narrow ? 13 : 15) * appearance.fontScale)
                                        font.weight: Font.DemiBold; color: appearance.palette.text
                                    }
                                }
                            }
                        }
                    }
                    Copy {
                        objectName: "managedScope"
                        text: page.label(page.chosen.status) + "  ·  " + page.label(page.chosen.scope)
                              + (page.chosen.skipped ? "  ·  " + page.label("已跳过") + " " + page.chosen.skipped : "")
                              + (page.chosen.limited ? "  ·  " + page.label("达到统计上限") : "")
                        color: ["partial","denied","blocked","unavailable","cancelled"].includes(page.chosen.state) ? appearance.palette.warning : appearance.palette.muted
                    }
                    Copy {
                        objectName: "managedPath"
                        visible: !!text; text: page.chosen.path || ""
                        wrapMode: Text.NoWrap; elide: Text.ElideMiddle
                        HoverHandler { id: pathHover }
                        DarkTip { visible: pathHover.hovered && parent.truncated; text: parent.text }
                    }
                    Copy {
                        objectName: "managedExplanation"
                        text: page.label(page.chosen.explanation)
                        color: appearance.palette.text
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        GlassButton {
                            objectName: "managedOpen"
                            text: page.chosen.tool || ""
                            iconName: "external"
                            enabled: !!page.chosen.key && !backend.busy
                            implicitHeight: 34; sideInset: 9
                            onClicked: backend.openStorageTool(page.chosen.key,false)
                        }
                        GlassButton {
                            objectName: "managedCleanup"
                            visible: page.service
                            text: "磁盘清理"; implicitHeight: 34; sideInset: 9
                            enabled: !backend.busy
                            onClicked: backend.openStorageTool(page.chosen.key,true)
                        }
                    }
                }
            }
        }
    }
}
