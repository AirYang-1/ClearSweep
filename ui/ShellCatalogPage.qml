import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 9
    readonly property var catalog: backend.shellCatalog
    readonly property var view: catalog.view
    readonly property var current: listing.currentItem ? listing.currentItem.modelData : null
    readonly property bool compact: width < 720 * appearance.fontScale
    readonly property var codes: ["","send","verb","extension"]
    readonly property var gaps: ({registry:"登记", send:"发送到", inventory:"软件登记", limit:"已达扫描上限", failed:"读取失败"})
    readonly property string partial: [view.stopped ? label(view.stopped) : "",
        ...view.gaps.map(k => label(gaps[k] || "待核对"))].filter(Boolean).join(" · ")
    readonly property int typeWidth: Math.round((compact && appearance.language !== "en-US" ? 96 : 124)*appearance.fontScale)
    readonly property int statusWidth: Math.round((compact?93:112)*appearance.fontScale)
    function label(text) { return appearance.localized(text,appearance.language) }
    function line(row) {
        return [label(row.category),label(row.location),row.name,row.path,row.target,row.ownerName,
            row.proofLabel ? label(row.proofLabel) : "",row.note ? label(row.note) : ""].filter(Boolean).join("\n")
    }
    component Caption: Text {
        textFormat: Text.PlainText; elide: Text.ElideRight
        color: appearance.palette.muted; font.pixelSize: Math.round(12*appearance.fontScale)
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 9
        StartupFilter {
            objectName: "shellKindFilter"; itemPrefix: "shellKind_"
            model: ["全部类型","发送到","右键命令","Shell 扩展"]
            currentIndex: page.codes.indexOf(page.view.kind)
            implicitWidth: Math.round(165*appearance.fontScale)
            Accessible.name: page.label("类型")
            onActivated: index => page.catalog.filter(page.codes[index],page.view.query,page.view.missing)
        }
        TextField {
            id: search
            objectName: "shellSourceSearch"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            implicitHeight: 35; leftPadding: 12; rightPadding: 8
            text: page.view.query; maximumLength: 256
            enabled: !backend.busy
            placeholderText: page.label(page.compact ? "搜索" : "软件、菜单、路径或 CLSID")
            Accessible.name: page.label("搜索桌面集成")
            color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
            font.pixelSize: Math.round(12*appearance.fontScale)
            selectByMouse: true
            onTextEdited: page.catalog.filter(page.view.kind,text,page.view.missing)
            Keys.onEscapePressed: page.catalog.filter(page.view.kind,"",page.view.missing)
            background: Rectangle {
                radius: 9; color: Qt.alpha(appearance.palette.overlay,.08)
                border.color: search.activeFocus ? appearance.primaryForeground : appearance.palette.line
                Behavior on border.color { ColorAnimation { duration: Math.round(130*appearance.motionScale) } }
            }
        }
        GlassButton {
            objectName: "shellMissingOnly"
            text: "仅目标缺失"; quiet: true; implicitHeight: 35
            selected: page.view.missing; enabled: !backend.busy
            iconName: selected ? "check" : ""
            onClicked: page.catalog.filter(page.view.kind,page.view.query,!page.view.missing)
        }
        GlassButton {
            objectName: "shellReset"
            iconName: "close"; quiet: true; implicitWidth: 35; implicitHeight: 35
            enabled: !backend.busy && !!(page.view.kind || page.view.missing || page.view.query)
            Accessible.name: page.label("清除筛选")
            onClicked: page.catalog.filter("","",false)
            DarkTip { visible: parent.hovered; text: page.label("清除筛选") }
        }
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 9
        Caption {
            objectName: "shellCatalogNote"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            wrapMode: Text.Wrap; maximumLineCount: 3
            color: page.partial ? appearance.palette.warning : appearance.palette.muted
            text: page.partial ? page.label("仅供查看") + " · " + page.partial :
                page.label("核对发送到入口、右键命令与扩展登记。只备份来源，不运行或移除。")
            HoverHandler { id: noteHover }
            DarkTip { visible: noteHover.hovered && parent.truncated; text: parent.text }
        }
        Caption {
            text: page.label("显示 %1 / %2 项").arg(page.view.count).arg(page.view.total)
            color: appearance.primaryForeground
        }
    }
    GlassPanel {
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 11; spacing: 6
            RowLayout {
                visible: listing.count>0
                Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18
                spacing: 10
                Caption { text: page.label("类型"); Layout.preferredWidth: page.typeWidth }
                Caption { text: page.label("名称与来源"); Layout.fillWidth: true }
                Caption { text: page.label("所属软件"); visible: !page.compact; Layout.preferredWidth: Math.round(page.width*.21) }
                Caption { text: page.label("目标状态"); Layout.preferredWidth: page.statusWidth }
            }
            Rectangle { visible: listing.count>0; Layout.fillWidth: true; implicitHeight: 1; color: appearance.palette.line }
            ListView {
                id: listing
                objectName: "shellCatalogList"
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; spacing: 3; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { width: 7 }
                model: page.view.rows
                onModelChanged: { currentIndex=page.view.rows.length ? 0 : -1; positionViewAtBeginning() }
                delegate: Item {
                    id: entry
                    required property int index
                    required property var modelData
                    objectName: "shellSource_" + index
                    width: ListView.view.width-8
                    height: Math.round((appearance.compactRows?46:53)*appearance.fontScale)
                    readonly property bool picked: ListView.isCurrentItem
                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.name + " · " + page.label(modelData.category) + " · " + page.label(modelData.status)
                    Accessible.onPressAction: listing.currentIndex = index
                    Rectangle {
                        anchors.fill: parent; anchors.leftMargin: 9; radius: 12
                        color: !entry.picked && hover.hovered ? Qt.alpha(appearance.palette.overlay,.055) : "transparent"
                        Behavior on color { ColorAnimation { duration: Math.round(130 * appearance.motionScale) } }
                    }
                    SelectionRow { anchors.fill: parent; visible: entry.picked; cornerRadius: 12 }
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 7; anchors.leftMargin: 18; anchors.rightMargin: 10; spacing: 10
                        ColumnLayout {
                            Layout.preferredWidth: page.typeWidth; Layout.maximumWidth: page.typeWidth; spacing: 1
                            Caption { objectName: "shellCategory_" + entry.index; text: page.label(entry.modelData.category); Layout.fillWidth: true; color: appearance.palette.text }
                            Caption { text: page.label(entry.modelData.location); Layout.fillWidth: true }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 1
                            Caption {
                                text: entry.modelData.name; Layout.fillWidth: true; Layout.minimumWidth: 0
                                color: appearance.palette.text; font.pixelSize: Math.round(13*appearance.fontScale)
                            }
                            Caption { text: entry.modelData.path; Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideMiddle }
                        }
                        Caption {
                            visible: !page.compact
                            Layout.preferredWidth: Math.round(page.width*.21); Layout.maximumWidth: Layout.preferredWidth
                            text: entry.modelData.ownerName || page.label("未确认归属")
                            color: entry.modelData.ownerName ? appearance.primaryForeground : appearance.palette.muted
                        }
                        Caption {
                            Layout.preferredWidth: page.statusWidth; Layout.maximumWidth: page.statusWidth
                            color: entry.modelData.state === "missing" ? appearance.palette.warning
                                : entry.modelData.state === "present" ? appearance.palette.success : appearance.palette.muted
                            text: page.label(entry.modelData.status)
                        }
                    }
                    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: listing.currentIndex=entry.index }
                    DarkTip { visible: hover.hovered; text: page.line(entry.modelData) }
                }
                ColumnLayout {
                    visible: !listing.count
                    anchors.centerIn: parent; width: parent.width-32; spacing: 12
                    LineIcon {
                        Layout.alignment: Qt.AlignHCenter; implicitWidth: 28; implicitHeight: 28
                        name: "layers"; ink: appearance.primaryForeground
                    }
                    Caption {
                        objectName: "shellEmpty"
                        Layout.fillWidth: true; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter
                        text: backend.busy ? appearance.localizedStatus(backend.status,appearance.language) :
                            page.label(page.view.ready ? "没有匹配的集成项" : "点击「开始扫描」核对桌面集成")
                    }
                }
            }
        }
    }
    Caption {
        visible: !!page.current
        objectName: "shellSourceTarget"
        Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideMiddle
        text: page.current ? [page.current.ownerName,page.current.target || page.current.clsid,
            page.current.note ? page.label(page.current.note) : ""].filter(Boolean).join("  ·  ") || page.current.path : ""
        HoverHandler { id: targetHover }
        DarkTip { visible: targetHover.hovered && parent.truncated; text: parent.text }
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 6
        GlassButton {
            objectName: "shellPrevious"; iconName: "previous"
            Accessible.name: page.label("上一页")
            enabled: !backend.busy && page.view.page>1
            implicitHeight: 35; implicitWidth: 36; quiet: true
            onClicked: page.catalog.turn(-1)
        }
        Caption { text: page.view.page+" / "+page.view.pages }
        GlassButton {
            objectName: "shellNext"; iconName: "next"
            Accessible.name: page.label("下一页")
            enabled: !backend.busy && page.view.page<page.view.pages
            implicitHeight: 35; implicitWidth: 36; quiet: true
            onClicked: page.catalog.turn(1)
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            objectName: "shellArchiveFolder"; quiet: true; iconName: "folder"
            text: page.compact ? "" : "备份目录"; implicitHeight: 36
            Accessible.name: page.label("打开备份目录")
            enabled: !backend.busy
            onClicked: backend.openBackupFolder(-2)
            DarkTip { visible: parent.hovered; text: page.label("打开备份目录") }
        }
        GlassButton {
            objectName: "shellCatalogDetails"; text: "详情"; quiet: true; implicitHeight: 36
            enabled: !backend.busy && !!page.current
            onClicked: page.catalog.details(listing.currentIndex)
        }
        GlassButton {
            objectName: "shellArchive"; text: "备份此项…"; primary: true; implicitHeight: 36
            enabled: !backend.busy && !!page.current && !!page.current.canBackup && !page.partial
            onClicked: page.catalog.backup(listing.currentIndex)
        }
    }
}
