import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "systemReviewPage"
    readonly property var review: backend.systemReview
    readonly property var chosen: review.selected
    property bool showLinks: false
    readonly property var entries: review.rows
    readonly property bool compact: width < 686 * appearance.fontScale
    readonly property var topic: review.topics.find(t => t.key === review.current) || ({})
    readonly property bool updates: review.current === "updates"
    readonly property var filter: review.filters.find(f => f.key === review.category) || ({})
    function label(key) { return appearance.localized(key || "", appearance.language) }
    function rowTitle(row) { return row.localizeTitle ? label(row.title) : (row.title || "") }
    function pick(index) {
        if (index < 0 || index >= entries.length || backend.busy) return
        review.select(entries[index].id)
        list.positionViewAtIndex(index, ListView.Contain)
        list.forceActiveFocus()
    }
    spacing: 10
    component Copy: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        font.pixelSize: Math.round(12 * appearance.fontScale)
        color: appearance.palette.muted
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }
    component Action: GlassButton {
        implicitHeight: 35; sideInset: 10
        enabled: !backend.busy
    }
    Connections {
        target: page.review
        function onRestartSearch() { query.clear() }
        function onSelectionChanged() { page.showLinks=false; info.contentY = 0 }
        function onRevealRow(index) { list.forceLayout(); list.positionViewAtIndex(index, ListView.Center) }
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 8
        Action {
            id: topicSelector
            objectName: "systemTopic"; iconName: "chevron"
            text: page.topic.title || ""; selected: true
            onClicked: sections.open()
            GlassPopup {
                id: sections
                y: topicSelector.height+4
                width: Math.max(topicSelector.width,Math.round(225*appearance.fontScale))
                implicitHeight: choices.implicitHeight+topPadding+bottomPadding
                contentItem: Column {
                    id: choices
                    Repeater {
                        model: page.review.topics
                        delegate: GlassMenuItem {
                            required property var modelData
                            objectName: "topic_"+modelData.key
                            width: choices.width
                            text: modelData.title; highlighted: modelData.key===page.review.current
                            onClicked: { sections.close(); page.review.choose(modelData.key) }
                        }
                    }
                }
            }
        }
        Item { Layout.fillWidth:true; Layout.minimumWidth:0 }
        Copy {
            Layout.fillWidth: false
            visible: !page.compact && page.review.ready && page.review.current==="components"
            text: page.label("当前账户 %1 项").replace("%1", page.review.userCount)
        }
        Action {
            objectName: "updateReviewHistory"
            visible: page.review.canExpand
            text: "补充更新历史"; iconName: page.compact ? "" : "clock"
            onClicked: page.review.requestExtra()
            DarkTip { visible: parent.hovered; text: page.label("单独读取本机更新历史与离线目录。") }
        }
        Copy {
            Layout.fillWidth: false
            visible: page.updates && page.review.ready && !backend.busy && !page.review.canExpand
            text: page.label("历史和目录已核对")
            color: appearance.primaryForeground
        }
        Action {
            objectName: "reviewProvisioned"
            visible: page.review.canCompare
            text: "核对新用户预装"; quiet: true
            iconName: page.compact ? "" : "layers"
            onClicked: page.review.compare()
            DarkTip { visible: parent.hovered; text: page.label("单独授权，只读核对新用户预装范围。") }
        }
        Copy {
            Layout.fillWidth: false
            visible: page.review.provisionedCount >= 0
            text: page.label("预装 %1 个系列").replace("%1",page.review.provisionedCount)
            color: appearance.primaryForeground
        }
        Action {
            objectName: "refreshSystemReview"; primary: page.review.ready; visible: page.review.ready
            iconName: "refresh"; text: page.compact ? "" : "重新核对"
            Accessible.name: page.label("重新核对")
            onClicked: page.review.refresh()
            DarkTip { visible: parent.hovered; text: page.label("重新核对当前范围，不自动申请授权。") + "  ·  F5" }
        }
    }
    GlassPanel {
        Layout.fillWidth: true; Layout.fillHeight: true
        visible: !page.review.ready
        ColumnLayout {
            id: prompt
            anchors.centerIn: parent
            width: Math.max(0, Math.min(parent.width-40,480))
            spacing: 15
            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                implicitWidth: 55; implicitHeight: 55; radius: 17
                color: Qt.alpha(appearance.accentColor,.1)
                border.color: Qt.alpha(appearance.accentColor,.24)
                LineIcon {
                    anchors.centerIn: parent
                    name: backend.busy ? "refresh" : (page.topic.glyph || "layers")
                    width: 25; height: 25; ink: appearance.primaryForeground
                    RotationAnimator on rotation {
                        running: page.visible && backend.busy && appearance.motionScale > 0
                        from: 0; to: 360; duration: 1450; loops: Animation.Infinite
                    }
                }
            }
            Copy {
                text: page.label(page.review.message)
                horizontalAlignment: Text.AlignHCenter; lineHeight: 1.24
                font.pixelSize: Math.round(14 * appearance.fontScale)
                color: page.review.hasWarning ? appearance.palette.warning : appearance.palette.text
            }
            Action {
                objectName: "readSystemReview"
                Layout.alignment: Qt.AlignHCenter
                text: page.review.hasWarning ? "重新核对" : "开始核对"
                visible: !backend.busy; primary: true; iconName: "search"; sideInset: 18
                onClicked: page.review.refresh()
            }
        }
    }
    Copy {
        visible: page.review.ready && !!text
        text: page.label(page.review.message)
        color: page.review.hasWarning ? appearance.palette.warning : appearance.primaryForeground
    }
    RowLayout {
        visible: page.review.ready
        Layout.fillWidth: true; spacing: 8
        TextField {
            id: query
            objectName: "systemReviewSearch"
            Layout.fillWidth: true; Layout.minimumWidth: 30; implicitHeight: 36
            color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
            placeholderText: page.label(page.topic.hint)
            font.pixelSize: Math.round(13 * appearance.fontScale)
            enabled: !backend.busy; maximumLength: 180; selectByMouse: true
            leftPadding: 36; rightPadding: 34
            onTextEdited: page.review.search(text)
            Keys.onDownPressed: page.pick(0)
            background: Rectangle {
                color: Qt.alpha(appearance.palette.panel,appearance.glassOpacity)
                radius: 10
                border.color: query.activeFocus ? appearance.palette.focus : appearance.palette.line
                LineIcon { name:"search"; width:16; height:16; x:11; anchors.verticalCenter:parent.verticalCenter; ink:appearance.palette.muted }
            }
            Action {
                objectName: "clearSystemReview"; visible: query.text.length>0
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                width: 33; height: 32; iconName:"close"; sideInset:5; quiet:true
                Accessible.name: page.label("清空搜索")
                onClicked: { query.clear(); page.review.search(""); query.forceActiveFocus() }
            }
        }
        Action {
            id: category
            objectName: "systemReviewFilter"; iconName: "chevron"; text: page.filter.title || "全部"
            onClicked: types.open()
            GlassPopup {
                id: types
                y: category.height+4; x: category.width-width
                width: Math.max(category.width,Math.round(188*appearance.fontScale))
                implicitHeight: options.implicitHeight + topPadding + bottomPadding
                contentItem: Column {
                    id: options
                    Repeater {
                        model: page.review.filters
                        delegate: GlassMenuItem {
                            required property var modelData
                            objectName: "systemFilter_" + modelData.key
                            width: options.width
                            text: modelData.title; highlighted: modelData.key === page.review.category
                            onClicked: { types.close(); page.review.filter(modelData.key) }
                        }
                    }
                }
            }
        }
        Copy { Layout.fillWidth: false; text: page.label("显示 %1 项").replace("%1",page.entries.length) }
    }
    RowLayout {
        visible: page.review.ready
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
        GlassPanel {
            Layout.preferredWidth: Math.max(205, Math.round(page.width*.46))
            Layout.fillHeight: true
            SelectionMarker {
                x: 4
                y: list.currentItem ? list.y + list.currentItem.y - list.contentY + (list.currentItem.height-height)/2 : 0
                visible: !!list.currentItem && y>=list.y && y+height<=list.y+list.height
            }
            ListView {
                id: list
                objectName: "systemReviewRows"
                anchors.fill: parent; anchors.margins: 8; anchors.leftMargin: 13
                clip: true; spacing: 3; boundsBehavior: Flickable.StopAtBounds
                model: page.entries
                enabled: !backend.busy
                currentIndex: page.entries.findIndex(r => r.id === page.chosen.id)
                activeFocusOnTab: true; keyNavigationEnabled: false
                Keys.onDownPressed: page.pick(currentIndex+1)
                Keys.onUpPressed: page.pick(currentIndex-1)
                Keys.onPressed: event => {
                    if (event.key===Qt.Key_Home || event.key===Qt.Key_End) {
                        page.pick(event.key===Qt.Key_Home ? 0 : count-1)
                        event.accepted=true
                    }
                }
                highlightMoveDuration: Math.round(115 * appearance.motionScale)
                ScrollBar.vertical: ScrollBar { width: 5 }
                delegate: GlassButton {
                    id: record
                    required property var modelData
                    required property int index
                    objectName: "systemReviewRow_"+index
                    width: Math.max(0,list.width-7); height: Math.ceil(58 * appearance.fontScale)
                    quiet:true; selected: modelData.id === page.chosen.id; focusPolicy: Qt.NoFocus
                    readonly property string badge: modelData.appCount>=0 ? page.label("%1 个应用").replace("%1",modelData.appCount)
                                                                         : page.label(modelData.tag)
                    Accessible.name: page.rowTitle(modelData) + " · " + badge + "\n" + modelData.subtitle
                    onClicked: page.pick(index)
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 9; anchors.rightMargin: 9; spacing: 9
                        Item {
                            Layout.preferredWidth: 27; Layout.preferredHeight: 27
                            scale: 1 + record.iconTravel * .08
                            Image {
                                id: logo; anchors.fill: parent; source: record.modelData.icon
                                asynchronous: true; sourceSize: Qt.size(56,56); fillMode: Image.PreserveAspectFit
                            }
                            LineIcon {
                                visible: logo.status!==Image.Ready
                                anchors.centerIn: parent; width: 21; height:21
                                name: record.modelData.glyph; ink:record.selected?appearance.primaryForeground:appearance.palette.muted
                            }
                        }
                        ColumnLayout {
                            spacing: 3; Layout.fillWidth: true; Layout.minimumWidth: 0
                            Copy {
                                id: name
                                text: page.rowTitle(record.modelData)
                                color: record.selected ? appearance.primaryForeground : appearance.palette.text
                                font.pixelSize: Math.round(13 * appearance.fontScale)
                                font.weight: record.selected ? Font.DemiBold : Font.Normal
                                wrapMode: Text.NoWrap; elide: Text.ElideRight
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Copy {
                                    Layout.fillWidth: false; text: record.badge
                                    font.pixelSize: Math.round(11 * appearance.fontScale)
                                    color: record.selected ? appearance.primaryForeground : appearance.palette.muted
                                    wrapMode: Text.NoWrap; elide: Text.ElideRight
                                }
                                Copy {
                                    id: subtitle
                                    text: record.modelData.subtitle
                                    font.pixelSize: Math.round(11 * appearance.fontScale)
                                    wrapMode: Text.NoWrap; elide: Text.ElideRight
                                }
                            }
                        }
                    }
                    DarkTip { visible: record.hovered && (name.truncated || subtitle.truncated); text: record.Accessible.name }
                }
            }
            Copy {
                visible: !page.entries.length; anchors.centerIn: parent; width: parent.width-24
                horizontalAlignment: Text.AlignHCenter; text: page.label("没有匹配项")
            }
        }
        GlassPanel {
            Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumWidth:0
            Flickable {
                id: info
                objectName:"systemReviewDetails"
                anchors.fill: parent; anchors.margins: 14
                clip:true; boundsBehavior:Flickable.StopAtBounds
                contentWidth: width; contentHeight: facts.implicitHeight
                ScrollBar.vertical: ScrollBar { width: 5 }
                ColumnLayout {
                    id: facts
                    visible: !!page.chosen.id
                    width: Math.max(0,info.width-10); spacing: 11
                    RowLayout {
                        Layout.fillWidth: true
                        Copy {
                            text: page.rowTitle(page.chosen)
                            color: appearance.palette.text; font.weight: Font.DemiBold
                            font.pixelSize: Math.round(15 * appearance.fontScale)
                        }
                        Action {
                            objectName: "reviewLinks"
                            visible: !!page.chosen.links?.length
                            implicitHeight: 31; sideInset: 8
                            iconName: page.compact ? "" : page.showLinks ? "previous" : "layers"
                            text: page.showLinks ? page.label("返回详情") : page.label("查看关联 %1").replace("%1",page.chosen.links?.length || 0)
                            translateLabel: false
                            onClicked: { page.showLinks=!page.showLinks; info.contentY=0 }
                        }
                    }
                    Copy {
                        text: page.label(page.showLinks ? (page.review.current==="components"
                                                ? "仅显示已读取的直接引用，点击已匹配项可跳转。"
                                                : "选择关联项查看同一次核对的结果。") : page.chosen.reason)
                        color: appearance.primaryForeground; lineHeight: 1.16
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: appearance.palette.line }
                    Repeater {
                        model: page.showLinks ? [] : page.chosen.fields || []
                        delegate: ColumnLayout {
                            required property var modelData
                            spacing: 2; Layout.fillWidth:true; Layout.minimumWidth:0
                            Copy { text: page.label(parent.modelData.name) }
                            Copy {
                                text: parent.modelData.localize ? page.label(parent.modelData.value) : parent.modelData.value
                                color: appearance.palette.text
                                font.pixelSize: Math.round(13 * appearance.fontScale)
                            }
                        }
                    }
                    Repeater {
                        model: page.showLinks ? page.chosen.links || [] : []
                        delegate: ItemDelegate {
                            id: related
                            required property var modelData
                            required property int index
                            objectName: "reviewRelation_"+index
                            Layout.fillWidth:true; Layout.minimumWidth:0; padding:8
                            hoverEnabled:true; enabled:modelData.found && !backend.busy
                            Accessible.name: (modelData.display || page.label(modelData.title))+" · "+modelData.target
                            onClicked: page.review.jump(modelData.target)
                            background: Rectangle {
                                radius:9; color:Qt.alpha(appearance.accentColor, related.hovered ? .14 : .05)
                                border.color: related.visualFocus ? appearance.palette.focus : appearance.palette.line
                                Behavior on color { ColorAnimation { duration: Math.round(110 * appearance.motionScale) } }
                            }
                            contentItem: ColumnLayout {
                                spacing:3
                                Copy { text: related.modelData.display || page.label(related.modelData.title) }
                                Copy {
                                    text: related.modelData.target
                                    color: related.enabled ? appearance.primaryForeground : appearance.palette.muted
                                }
                            }
                            HoverHandler { cursorShape: related.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
                        }
                    }
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 7
        Repeater {
            model: page.review.destinations
            delegate: Action {
                required property var modelData
                objectName: "systemReviewTool_"+modelData.key
                text: modelData.title; iconName: page.compact ? "" : modelData.icon; quiet:true
                onClicked: page.review.openTool(modelData.key)
            }
        }
        Item { Layout.fillWidth:true; Layout.minimumWidth:0 }
        Action {
            id: copy
            objectName:"copySystemIdentifier"; iconName:"copy"
            readonly property string label: copied.running ? "已复制" : "复制标识"
            visible: !!page.chosen.canCopy
            text: page.compact ? "" : label
            Accessible.name: page.label(label)
            onClicked: if (page.review.copyIdentifier()) copied.restart()
            Timer { id: copied; interval: 1450 }
            Connections { target: page.review; function onSelectionChanged() { copied.stop() } }
            DarkTip { visible: parent.hovered; text: page.label(copy.label) }
        }
    }
}
