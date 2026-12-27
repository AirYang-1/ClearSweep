import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    spacing: 10
    property bool detailed:false
    readonly property bool detailOpen: inspector.visible
    readonly property bool compact: width < 720 * appearance.fontScale
    readonly property var report: backend.startupOrigins
    readonly property var entries: report.items || []
    readonly property var selected: listing.currentItem ? listing.currentItem.modelData : null
    readonly property var sources: detailed ? ["全部类型","服务","计划任务"] : ["全部来源","Run","启动快捷方式","RunOnce","登录任务","服务"]
    readonly property var kinds: detailed ? ["","service","task"] : ["","run","link","once","task","service"]
    readonly property var runtimes: ({running:"正在运行",stopped:"已停止",paused:"已暂停",pending:"状态切换中",
        disabled:"已禁用",queued:"等待运行",ready:"就绪",unknown:"无法确认"})
    readonly property var runtimeFilters: ["全部状态","正在运行","已停止","就绪","配置已禁用","有关联服务","无法确认"]
    readonly property var states: ({enabled:"已启用", disabled:"已禁用", registered:"已注册", unknown:"无法确认",
                                    auto:"自动启动", manual:"手动启动", once:"一次性", "trigger-off":"触发器已禁用"})
    readonly property var proofs: ({program:"目标与软件图标或卸载程序路径一致", directory:"目标在唯一登记的安装目录内",
        shared:"多个软件登记匹配该路径", host:"共享宿主，实际程序不确定", inventory:"软件清单不完整，暂不判断归属",
        none:"没有匹配的软件登记", unresolved:"未解析出本机可执行文件", ambiguous:"命令路径含空格且缺少引号",
        "non-exec":"非程序动作，未解析目标"})
    readonly property var gaps: ({inventory:"软件登记", run:"启动项", task:detailed?"计划任务":"登录任务", service:"服务",
                                  dependency:"依赖读取受限",state:"运行状态受限",
                                  limit:"已达扫描上限", failed:"读取失败"})
    readonly property var rows: {
        const words = search.text.trim().toLowerCase().split(/\s+/).filter(Boolean)
        const kind = kinds[filter.currentIndex]
        const found = []
        for (let i=0; i<entries.length; ++i) {
            const entry = entries[i]
            if ((kind && kind !== entry.kind) || (unassigned.selected && entry.owner)) continue
            if (detailed && !inState(entry, runtimeFilter.currentIndex)) continue
            if (words.length) {
                const text = [entry.name,entry.source,entry.target,entry.owner,entry.publisher,
                              account(entry),entry.trigger,kindName(entry),state(entry),proof(entry),entry.code,
                              detailed ? [runtime(entry),entry.requires,entry.groups,entry.requiredBy,
                                          inspector.triggers(entry),inspector.conditions(entry)].join(" ") : ""].join(" ").toLowerCase()
                if (!words.every(word => text.includes(word))) continue
            }
            found.push(Object.assign({sourceIndex:i}, entry))
        }
        return found
    }
    readonly property string incomplete: [report.stopped ? label(report.stopped) : "",
        ...(report.gaps || []).map(k => label(gaps[k] || "无法确认"))].filter(Boolean).join(" · ")
    readonly property int kindWidth: Math.round((compact ? 101 : 121) * appearance.fontScale)
    readonly property int nameWidth: Math.round((width - kindWidth - 78) * (compact ? .55 : .40))
    readonly property int accountWidth: compact ? 0 : Math.round(width*.2)
    function label(key) { return appearance.localized(key, appearance.language) }
    function kindName(r) { return label(sources[kinds.indexOf(r.kind)] || "来源") }
    function state(r) { return label(states[r.state] || "无法确认") }
    function runtime(r) { return label(runtimes[r.runtime] || "无法确认") }
    function inState(r, index) {
        if (index===4) return r.state==="disabled"
        if (index===5) return (r.requires||[]).length+(r.requiredBy||[]).length+(r.groups||[]).length>0
        return index<=0 || r.runtime===["","running","stopped","ready","","","unknown"][index]
    }
    function locate(code) {
        search.clear()
        filter.currentIndex=1
        runtimeFilter.currentIndex=0
        unassigned.selected=false
        const index=rows.findIndex(e=>e.code.toLowerCase()===code.toLowerCase())
        if (index>=0) {
            listing.currentIndex=index
            listing.positionViewAtIndex(index,ListView.Contain)
        }
    }
    function proof(r) { return label(proofs[r.proof] || "无法确认") }
    function account(r) {
        if (r.scope === "current") return label("当前用户")
        if (r.scope === "admin") return label("管理员登录")
        if (r.scope === "all") return label("所有用户")
        if (r.scope === "group") return label("用户组") + " · " + r.account
        return r.account || label("无法确认")
    }
    function identity(r) {
        return (detailed ? runtime(r)+" · "+state(r)+"    " : r.kind === "task" ? label("登录触发") + " · " + (r.trigger || label("未限定用户")) + "    " : "")
            + label(r.kind === "run" || r.kind === "once" || r.kind === "link" ? "范围" : "执行账户")
            + " · " + account(r)
    }
    component Caption: Text {
        textFormat: Text.PlainText
        color: appearance.palette.muted
        elide: Text.ElideRight
        font.pixelSize: Math.round(12 * appearance.fontScale)
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 9
        StartupFilter {
            id: filter
            objectName: "originFilter"
            itemPrefix: "originKind_"
            model: page.sources
            implicitWidth: Math.round(153 * appearance.fontScale)
            Accessible.name: page.label("来源")
        }
        StartupFilter {
            id:runtimeFilter; visible:page.detailed
            objectName:"runtimeFilter";itemPrefix:"runtimeKind_"
            model:page.runtimeFilters;implicitWidth:Math.round(149 * appearance.fontScale)
            Accessible.name:page.label("运行状态")
        }
        TextField {
            id: search
            objectName: "originSearch"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            implicitHeight: 35
            leftPadding: 32; rightPadding: 8
            placeholderText: page.label(page.compact ? "搜索" : page.detailed ? "名称、依赖、触发器或路径" : "软件、账户或路径")
            font.pixelSize: Math.round(12 * appearance.fontScale)
            Accessible.name: page.label("搜索启动来源")
            color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
            selectByMouse: true
            Keys.onEscapePressed: clear()
            background: Rectangle {
                radius: 9
                color: Qt.alpha(appearance.palette.overlay, .08)
                border.color: search.activeFocus ? appearance.primaryForeground : appearance.palette.line
                Behavior on border.color { ColorAnimation { duration: Math.round(135 * appearance.motionScale) } }
                LineIcon { name: "search"; width: 15; height: 15; x: 10; anchors.verticalCenter: parent.verticalCenter; ink: appearance.palette.muted }
            }
        }
        GlassButton {
            id: unassigned
            objectName: "originUnassigned"
            quiet: true; implicitHeight: 35
            text: "仅未归属"; iconName: selected ? "check" : ""
            onClicked: selected = !selected
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Caption {
            objectName: "originCoverage"
            Layout.fillWidth: true; Layout.minimumWidth: 0
            wrapMode: Text.Wrap; maximumLineCount: 3
            color: page.incomplete ? appearance.palette.warning : appearance.palette.muted
            text: page.incomplete ? page.label("部分结果") + " · " + page.incomplete
                : page.detailed ? page.label("当前状态快照。服务按名称列出，计划任务每个动作一行。")
                : page.label("仅核对可读取的配置。服务显示启动方式，登录任务按触发器和动作列出。")
            HoverHandler { id: coverageHover }
            DarkTip { visible: coverageHover.hovered && parent.truncated; text: parent.text }
        }
        Caption {
            objectName: "originTotal"
            text: page.label("显示 %1 / %2 项").arg(page.rows.length).arg(page.entries.length)
            color: appearance.primaryForeground
        }
    }
    GlassPanel {
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 12; spacing: 7
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; spacing: 10
                Caption { text: page.label(page.detailed?"服务与任务":"启动项目"); Layout.preferredWidth: page.nameWidth }
                Caption { text: page.label(page.detailed?"运行状态":"来源"); Layout.preferredWidth: page.kindWidth }
                Caption { text: page.label("所属软件"); Layout.fillWidth: true; Layout.minimumWidth: 0 }
                Caption { visible: !page.compact; text: page.label("账户或范围"); Layout.preferredWidth: page.accountWidth }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: appearance.palette.line }
            ListView {
                id: listing
                objectName: "originList"
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true; spacing: 4; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { width: 7 }
                model: page.rows
                onModelChanged: {
                    currentIndex = page.rows.length ? 0 : -1
                    positionViewAtBeginning()
                }
                delegate: Item {
                    id: entry
                    required property var modelData
                    required property int index
                    objectName: "originRow_" + modelData.sourceIndex
                    width: ListView.view.width - 8
                    height: Math.round((appearance.compactRows ? 45 : 51) * appearance.fontScale)
                    readonly property bool picked: ListView.isCurrentItem
                    readonly property var dataRow: modelData
                    Accessible.role: Accessible.ListItem
                    Accessible.name: dataRow.name + " · " + page.kindName(dataRow) + " · " + (dataRow.owner || page.proof(dataRow))
                    Accessible.onPressAction: listing.currentIndex = index
                    Rectangle {
                        anchors.fill: parent; anchors.leftMargin: 9; radius: 12
                        color: !entry.picked && hover.hovered ? Qt.alpha(appearance.palette.overlay, 0.055) : "transparent"
                        Behavior on color { ColorAnimation { duration: Math.round(130 * appearance.motionScale) } }
                    }
                    SelectionRow { anchors.fill: parent; visible: entry.picked; cornerRadius: 12 }
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 7; anchors.leftMargin: 18; anchors.rightMargin: 10; spacing: 10
                        ColumnLayout {
                            Layout.preferredWidth: page.nameWidth; Layout.maximumWidth: page.nameWidth
                            spacing: 1
                            Caption { text: entry.dataRow.name || "—"; Layout.fillWidth: true; color: appearance.palette.text }
                            Caption {
                                text: page.detailed ? page.kindName(entry.dataRow)+" · "+(entry.dataRow.kind==="service"?entry.dataRow.code:entry.dataRow.source)
                                                    : entry.dataRow.target || entry.dataRow.source
                                Layout.fillWidth: true; elide: Text.ElideMiddle
                            }
                        }
                        ColumnLayout {
                            Layout.preferredWidth: page.kindWidth; Layout.maximumWidth: page.kindWidth
                            spacing: 1
                            Caption {
                                text: page.detailed?page.runtime(entry.dataRow):page.kindName(entry.dataRow)
                                Layout.fillWidth:true; color:entry.dataRow.runtime==="running"?appearance.palette.success:appearance.palette.text
                            }
                            Caption { text: page.state(entry.dataRow); Layout.fillWidth: true }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 1
                            Caption {
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: entry.dataRow.owner || page.label("未确认归属")
                                color: entry.dataRow.owner ? appearance.primaryForeground : appearance.palette.muted
                            }
                            Caption {
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: entry.dataRow.owner ? (entry.dataRow.publisher === "未知发布者" ? page.label("未知发布者")
                                    : entry.dataRow.publisher) : page.proof(entry.dataRow)
                            }
                        }
                        Caption {
                            visible: !page.compact
                            Layout.preferredWidth: page.accountWidth; Layout.maximumWidth: page.accountWidth
                            text: page.account(entry.dataRow); elide: Text.ElideMiddle
                        }
                    }
                    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                    TapHandler {
                        onTapped: listing.currentIndex = entry.index
                        onDoubleTapped: if(page.detailed) {listing.currentIndex=entry.index;inspector.open()}
                    }
                    DarkTip {
                        visible: hover.hovered
                        text: [entry.dataRow.name, entry.dataRow.owner, page.identity(entry.dataRow), page.proof(entry.dataRow),
                               entry.dataRow.source, entry.dataRow.target].filter(Boolean).join("\n")
                    }
                }
                Caption {
                    visible: !listing.count && !backend.busy; anchors.centerIn: parent
                    text: page.label(page.entries.length ? "没有符合条件的启动项" : "没有发现启动入口")
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true; Layout.minimumWidth: 0
            spacing: 4
            Repeater {
                model: page.selected ? [page.identity(page.selected),
                    [page.proof(page.selected),page.selected.evidence].filter(Boolean).join(" · "),
                    page.label("来源") + " · " + page.selected.source,
                    page.label("目标路径") + " · " + (page.selected.target || "—")].concat(page.detailed?[
                        page.selected.kind==="task"?inspector.triggers(page.selected):inspector.dependencies(page.selected)] : []) : []
                Caption {
                    required property string modelData
                    required property int index
                    objectName: "originDetail_" + index
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    text: modelData; elide: Text.ElideMiddle
                    color: index === 0 ? appearance.palette.text : index === 1 && page.selected && page.selected.owner
                        ? appearance.primaryForeground : appearance.palette.muted
                    HoverHandler { id: detailHover }
                    DarkTip { visible: detailHover.hovered && parent.truncated; text: parent.text }
                }
            }
        }
        ColumnLayout {
            spacing: 5
            GlassButton {
                visible:page.detailed;objectName:"originInspect"
                Layout.fillWidth:true;primary:true;implicitHeight:33;iconName:"info";text:"运行详情"
                enabled:!!page.selected&&!backend.busy
                onClicked:inspector.open()
            }
            GlassButton {
                objectName: "originCopySource"
                Layout.fillWidth: true
                iconName: "copy"; text: "复制来源"; quiet: true; implicitHeight: 33
                enabled: !!page.selected && !!page.selected.source && !backend.busy
                onClicked: backend.copyStartupOrigin(page.selected.sourceIndex, "source")
            }
            GlassButton {
                objectName: "originCopyTarget"
                Layout.fillWidth: true
                iconName: "copy"; text: "复制目标"; quiet: true; implicitHeight: 33
                enabled: !!page.selected && !!page.selected.target && !backend.busy
                onClicked: backend.copyStartupOrigin(page.selected.sourceIndex, "target")
            }
        }
    }
    ServiceTaskDetails {
        id:inspector
        sourceView:page
        onLocateRequested:code=>page.locate(code)
    }
}
