import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 10
    readonly property var tools: backend.windowsTools
    readonly property bool starred: category.currentIndex === 1
    readonly property bool sorting: starred && !query.text.trim()
    readonly property var groups: ["软件和启动","存储和索引","设备和电源","更新与恢复"]
    function trLabel(value) { return appearance.localized(value, appearance.language) }
    readonly property var entries: tools.catalog.map(t => {
        const terms = [t.title, t.hint, t.destination, groups[t.group], t.keywords]
        for (const lang of ["zh-TW","en-US","ja-JP"])
            for (const term of [t.title, t.hint, groups[t.group]])
                terms.push(appearance.localized(term, lang))
        return Object.assign({}, t, {keywords:terms.join(" ").toLowerCase()})
    })
    readonly property var matches: {
        const pins = tools.pins, terms = query.text.trim().toLowerCase().split(/\s+/).filter(Boolean)
        const filtered = entries.filter(t => (category.currentIndex === 0 ||
                (starred ? pins.includes(t.key) : t.group === category.currentIndex - 2))
            && terms.every(word => t.keywords.includes(word)))
        const rank = t => pins.includes(t.key) ? pins.indexOf(t.key) : pins.length + t.index
        return filtered.sort((a,b) => rank(a) - rank(b))
    }
    Component.onCompleted: tools.reload()
    Connections {
        target: page.tools
        function onLocate(index) {
            category.currentIndex = 0
            query.text = page.trLabel(page.entries[index].title)
            view.contentY = 0
        }
    }
    RowLayout {
        spacing: 10
        Layout.fillWidth: true
        TextField {
            id: query
            objectName: "toolQuery"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            implicitHeight: 38; leftPadding: 37; rightPadding: 40
            maximumLength: 96; selectByMouse: true
            font.pixelSize: Math.round(13 * appearance.fontScale)
            color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
            placeholderText: page.trLabel("搜索 Windows 工具")
            onTextChanged: view.contentY = 0
            background: Rectangle {
                radius: 10; border.color: query.activeFocus ? appearance.primaryForeground : appearance.palette.line
                color: Qt.alpha(appearance.palette.overlay, .055)
                LineIcon { x:12; anchors.verticalCenter:parent.verticalCenter; name:"search"; ink:appearance.palette.muted; width:17; height:17 }
            }
            GlassButton {
                objectName: "clearToolQuery"; visible: !!query.text
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                width: 36; height: 34; quiet: true; iconName: "close"
                Accessible.name: page.trLabel("清空搜索")
                onClicked: query.clear()
            }
        }
        StartupFilter {
            id: category
            objectName: "toolCategory"; itemPrefix: "toolGroup"
            model: ["所有工具","我的常用"].concat(page.groups)
            implicitWidth: Math.round(179 * appearance.fontScale); implicitHeight: 38
            onActivated: view.contentY = 0
        }
        GlassButton {
            objectName: "favoriteTools"; text: "常用"; selected: page.starred
            iconName: selected ? "star-filled" : "star"; implicitHeight: 38
            onClicked: { category.currentIndex = page.starred ? 0 : 1; query.clear(); view.contentY = 0 }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
            objectName: "toolMessage"
            font.pixelSize: Math.round(12 * appearance.fontScale)
            color: page.tools.problem ? appearance.palette.warning : appearance.palette.muted
            text: page.trLabel(page.tools.problem || (page.sorting && page.matches.length
                ? "用箭头调整常用工具的顺序。更改只保存在本机。"
                : "点击星标置顶。打开工具只会跳转到 Windows，设置由你更改。"))
        }
        Text {
            color: appearance.palette.muted; font.pixelSize: Math.round(12 * appearance.fontScale)
            text: page.matches.length + " / " + page.entries.length
        }
        GlassButton {
            visible: !!page.tools.problem; objectName: "reloadTools"; implicitHeight: 31
            text: "重新加载"; iconName: "refresh"; onClicked: page.tools.reload()
        }
    }
    Flickable {
        id: view
        objectName: "toolList"
        Layout.fillWidth:true; Layout.fillHeight:true
        contentWidth: width; contentHeight: grid.implicitHeight
        boundsBehavior: Flickable.StopAtBounds; clip:true
        ScrollBar.vertical: ScrollBar { width: 6 }
        function reveal(card) {
            if (card.y < contentY) contentY = card.y
            else if (card.y + card.height > contentY + height) contentY = card.y + card.height - height
        }
        GridLayout {
            id: grid
            width: Math.max(0, view.width - 10)
            columns: !page.starred && width >= 760 * appearance.fontScale ? 2 : 1
            columnSpacing: 10; rowSpacing: 10
            Repeater {
                model: page.matches
                delegate: GlassPanel {
                    id: card
                    required property var modelData
                    required property int index
                    readonly property int number: modelData.index
                    readonly property bool pinned: page.tools.pins.includes(modelData.key)
                    Layout.fillWidth: true; Layout.fillHeight:true
                    Layout.preferredWidth: (grid.width - grid.columnSpacing*(grid.columns-1))/grid.columns
                    Layout.minimumWidth: 0
                    implicitHeight: Math.max(84, body.implicitHeight + 26)
                    radius: 14
                    border.color: primary.hovered || primary.visualFocus ? appearance.primaryForeground : appearance.palette.line
                    RowLayout {
                        id: body
                        anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 13
                        anchors.verticalCenter: parent.verticalCenter; spacing: 8
                        Rectangle {
                            width:36; height:36; radius:11; color:Qt.alpha(appearance.accentColor,.12)
                            LineIcon {
                                anchors.centerIn:parent; name:card.modelData.icon; ink:appearance.primaryForeground
                                scale: 1 + .08 * primary.iconTravel
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                            Text {
                                objectName: "systemToolTitle" + card.number
                                Layout.fillWidth:true; Layout.minimumWidth:0; wrapMode:Text.Wrap
                                text:page.trLabel(card.modelData.title); color:appearance.palette.text
                                font.pixelSize:Math.round(14 * appearance.fontScale); font.weight:Font.DemiBold
                            }
                            Text {
                                objectName: "systemToolHint" + card.number
                                Layout.fillWidth:true; Layout.minimumWidth:0; wrapMode:Text.Wrap
                                text:page.trLabel(card.modelData.hint); color:appearance.palette.muted
                                font.pixelSize: Math.round(12 * appearance.fontScale)
                            }
                        }
                        Repeater {
                            model: page.sorting ? [-1,1] : []
                            delegate: GlassButton {
                                required property int modelData
                                objectName: (modelData < 0 ? "toolUp" : "toolDown") + card.number
                                visible: page.matches.length > 1
                                enabled: page.tools.canEdit && card.index + modelData >= 0 && card.index + modelData < page.matches.length
                                Accessible.name: page.trLabel(modelData < 0 ? "上移" : "下移")
                                iconName: "chevron"; rotation: modelData < 0 ? 180 : 0
                                implicitWidth: 32; implicitHeight: 34; quiet: true
                                onActiveFocusChanged: if (activeFocus) view.reveal(card)
                                onClicked: page.tools.edit(card.number, modelData)
                            }
                        }
                        GlassButton {
                            id: star
                            objectName: "pinTool" + card.number
                            enabled: page.tools.canEdit; selected: card.pinned
                            Accessible.name: page.trLabel(card.pinned ? "取消置顶" : "添加到常用")
                            iconName: card.pinned ? "star-filled" : "star"
                            implicitWidth: 34; implicitHeight: 34; quiet: true
                            onActiveFocusChanged: if (activeFocus) view.reveal(card)
                            onClicked: page.tools.edit(card.number, 0)
                            DarkTip { visible:star.hovered; text:star.Accessible.name }
                        }
                        GlassButton {
                            objectName: "reviewSystemStorage" + card.number
                            visible: card.modelData.key === "storage"
                            iconName: "layers"; implicitWidth: 34; implicitHeight: 34; quiet: true
                            enabled: !backend.busy
                            Accessible.name: page.trLabel("系统存储")
                            onActiveFocusChanged: if (activeFocus) view.reveal(card)
                            onClicked: backend.showWindowsStorage("")
                            DarkTip { visible: parent.hovered; text: page.trLabel("系统存储") }
                        }
                        GlassButton {
                            id: primary
                            objectName: "systemToolOpen" + card.number
                            readonly property bool inspectIndex: card.modelData.key === "index"
                            text: inspectIndex ? "查看" : "打开"
                            Accessible.name: displayLabel + " " + page.trLabel(card.modelData.title)
                            implicitHeight: 35; iconName: inspectIndex ? "next" : "external"
                            enabled: !inspectIndex || !backend.busy
                            onActiveFocusChanged: if (activeFocus) view.reveal(card)
                            onClicked: primary.inspectIndex ? backend.showIndexReview(true) : backend.openSystemTool(card.number)
                            DarkTip {
                                visible: primary.hovered
                                text: page.trLabel(card.modelData.title) + "\n"
                                    + (primary.inspectIndex ? page.trLabel(card.modelData.hint) : card.modelData.destination)
                            }
                        }
                    }
                }
            }
        }
        Text {
            objectName: "toolEmpty"; visible: !page.matches.length
            anchors.centerIn:parent; width:parent.width-24; horizontalAlignment:Text.AlignHCenter; wrapMode:Text.Wrap
            font.pixelSize: Math.round(13 * appearance.fontScale); color:appearance.palette.muted
            text:page.trLabel(page.starred && !page.tools.pins.length
                ? "还没有常用工具。返回所有工具，点击星标即可添加。"
                : "没有匹配的工具。试试其他关键词或类别。")
        }
    }
}
