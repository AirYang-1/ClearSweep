import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "folderActivityPage"
    signal exclusionsRequested()
    readonly property var live: backend.folderActivity
    readonly property var info: live.state
    readonly property bool compact: width < 790 * appearance.fontScale
    readonly property bool available: !backend.busy && !backend.uninstallQueue.running
    readonly property int fontSize: Math.round(13 * appearance.fontScale)
    function label(key) { return appearance.localized(key || "",appearance.language) }
    spacing: 10

    component Caption: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        color: appearance.palette.muted; font.pixelSize: page.fontSize
        textFormat: Text.PlainText
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
        HoverHandler { id: hover }
        DarkTip { visible: hover.hovered && parent.truncated; text: parent.text }
    }
    component Action: GlassButton {
        implicitHeight: 35; sideInset: page.compact ? 9 : 13
        enabled: page.available
    }

    RowLayout {
        spacing: 8
        Action {
            objectName: "chooseActivityFolder"
            text: "选择目录"; iconName: "folder"
            onClicked: page.live.choose()
        }
        Caption {
            objectName: "activityFolder"
            text: page.info.folder || page.label("选择一个普通子目录")
            color: page.info.folder ? appearance.palette.text : appearance.palette.muted
            elide: Text.ElideMiddle
        }
        StartupFilter {
            objectName: "activityDuration"; itemPrefix: "activitySeconds"
            translateItems: false
            model: ["15 s","30 s","60 s"]
            currentIndex: page.info.durations.indexOf(page.info.duration)
            implicitWidth: Math.round(87 * appearance.fontScale)
            enabled: page.available
            Accessible.name: page.label("观察时长")
            onActivated: index => page.live.duration(page.info.durations[index])
        }
        Action {
            objectName: "startActivity"
            primary: true; text: "开始观察"; iconName: page.compact ? "" : "pulse"
            visible: !page.info.observing
            enabled: page.available && !!page.info.folder
            onClicked: page.live.preview()
            DarkTip { visible: parent.hovered; text: parent.displayLabel+" · F5" }
        }
        Action {
            objectName: "stopActivity"
            text: "停止观察"; visible: page.info.observing
            enabled: !backend.scanStopping
            onClicked: backend.cancelScan()
        }
    }
    GlassPanel {
        Layout.fillWidth: true; implicitHeight: 88 * appearance.fontScale
        border.color: page.info.observing ? Qt.alpha(appearance.primaryForeground,0.58) : appearance.palette.line
        Behavior on border.color { ColorAnimation { duration: Math.round(180 * appearance.motionScale) } }
        RowLayout {
            anchors.fill: parent; anchors.margins: 15
            spacing: Math.max(10,page.width * 0.018)
            ColumnLayout {
                Layout.preferredWidth: page.width * 0.22; Layout.fillWidth: true
                spacing: 3
                Caption { text: page.label("已观察") }
                Caption {
                    objectName: "activityElapsed"
                    text: page.info.elapsed.toFixed(1)+" s"
                    color: appearance.palette.text; font.pixelSize: Math.round(21 * appearance.fontScale)
                    font.weight: Font.DemiBold
                }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 3; radius: 2
                    color: appearance.palette.line
                    Rectangle {
                        height: parent.height; radius: 2; color: appearance.primaryForeground
                        width: parent.width*Math.min(1,page.info.elapsed/page.info.span)
                        Behavior on width {
                            enabled: page.info.observing && page.info.elapsed>0
                            NumberAnimation { duration: Math.round(210*appearance.motionScale); easing.type: Easing.OutCubic }
                        }
                    }
                }
            }
            Repeater {
                model: 2
                delegate: RowLayout {
                    id: meter
                    required property int index
                    readonly property var current: page.info.rates[index]
                    Layout.fillWidth: true; Layout.preferredWidth: page.width * 0.35
                    spacing: 12
                    Rectangle { implicitWidth: 1; implicitHeight: 46; color: appearance.palette.line }
                    ColumnLayout {
                        spacing: 6; Layout.fillWidth: true
                        Caption {
                            text: (page.info.drive?page.info.drive+"   ":"")+page.label(meter.index?"卷写入":"卷读取")
                        }
                        Caption {
                            objectName: "activityRate"+meter.index
                            text: meter.current.value; color: appearance.palette.text
                            font.pixelSize: Math.round((page.compact?16:19) * appearance.fontScale)
                            font.weight: Font.DemiBold
                        }
                    }
                    Canvas {
                        id: plot
                        visible: !page.compact
                        Layout.preferredWidth: Math.min(115,page.width*0.093); Layout.preferredHeight: 39
                        readonly property var samples: meter.current.series
                        readonly property color ink: appearance.primaryForeground
                        readonly property real glow: appearance.glowLevel
                        onSamplesChanged: requestPaint()
                        onInkChanged: requestPaint()
                        onGlowChanged: requestPaint()
                        onVisibleChanged: if(visible) requestPaint()
                        onPaint: {
                            let c=getContext("2d")
                            c.reset(); c.clearRect(0,0,width,height)
                            c.lineWidth=1; c.strokeStyle=Qt.alpha(ink,0.16)
                            c.beginPath(); c.moveTo(0,height-3);c.lineTo(width,height-3);c.stroke()
                            let peak=Math.max(1,...samples)
                            if(samples.length<2) return
                            c.lineJoin="round"; c.lineCap="round"; c.beginPath()
                            let gap=true
                            for(let i=0;i<samples.length;i++) {
                                if(samples[i]<0) {gap=true;continue}
                                let x=2+(width-4)*i/(samples.length-1)
                                let y=height-3-(height-6)*samples[i]/peak
                                if(gap) c.moveTo(x,y); else c.lineTo(x,y)
                                gap=false
                            }
                            c.strokeStyle=Qt.alpha(ink,Math.min(0.24,0.12*glow));c.lineWidth=5;c.stroke()
                            c.strokeStyle=ink;c.lineWidth=1.55;c.stroke()
                        }
                    }
                }
            }
        }
    }
    Caption {
        text: page.label(page.info.independent); wrapMode: Text.Wrap
        font.pixelSize: Math.round(12 * appearance.fontScale)
    }
    RowLayout {
        spacing: 7
        StartupFilter {
            objectName: "activityFilter"; itemPrefix:"activityFilterKind"
            model: page.info.kinds; currentIndex: page.info.kind
            implicitWidth: Math.round(142*appearance.fontScale)
            Accessible.name: page.label("变化类型")
            onActivated: index=>page.live.selectFilter(index)
        }
        Caption {
            objectName: "activityTotal"
            text: page.label("变化")+"  "+events.count+" / "+page.info.count
                   +(page.compact || page.info.files<0 ? "" : "    ·    "+page.label("当前文件")+"  "+page.info.files
                    +"    ·    "+page.label("已跳过")+"  "+page.info.omitted)
        }
        Action {
            objectName: "activityOwners"
            text: "查询占用"; iconName: page.compact ? "" : "search"
            enabled: page.available && page.info.canInspect
            onClicked: page.live.inspect()
        }
        Action {
            objectName: "exportActivity"
            text: "导出 CSV"; iconName: page.compact ? "" : "export"
            enabled: page.available && events.count>0
            onClicked: page.live.exportEvents()
            DarkTip { visible: parent.hovered; text: page.label("仅导出当前筛选结果，文件名用编号代替。") }
        }
        Action {
            objectName: "clearActivity"
            quiet: true; text:"清空"
            enabled: page.available && (!!page.info.folder || !!page.info.message)
            onClicked: page.live.clear()
        }
    }
    GlassPanel {
        Layout.fillWidth: true; Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 10; spacing: 4
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 15; implicitHeight: 28
                spacing: 12
                Caption { Layout.fillWidth: false; Layout.preferredWidth: 66*appearance.fontScale; text:page.label("时间") }
                Caption { Layout.fillWidth: false; Layout.preferredWidth: 78*appearance.fontScale; text:page.label("变化类型") }
                Caption { text:page.label("文件名") }
                Caption {
                    Layout.fillWidth: false; Layout.preferredWidth: 156*appearance.fontScale
                    text:page.label("文件长度"); horizontalAlignment: Text.AlignRight
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: appearance.palette.line }
            ListView {
                id: events
                objectName: "activityEvents"
                Layout.fillWidth: true; Layout.fillHeight: true
                model: page.live.rows; clip: true; spacing: 3; keyNavigationEnabled: true
                activeFocusOnTab: true
                ScrollBar.vertical: ScrollBar { width: 5 }
                Keys.onReturnPressed: if(currentItem)page.live.select(currentItem.modelData.key)
                Keys.onSpacePressed: if(currentItem)page.live.select(currentItem.modelData.key)
                delegate: Rectangle {
                    id: eventItem
                    required property var modelData
                    required property int index
                    objectName: "activityRow"+index
                    readonly property bool chosen: page.info.selected===modelData.key
                    readonly property bool over: eventHover.hovered || (ListView.isCurrentItem && events.activeFocus)
                    width: events.width-5; height: 39 * appearance.fontScale; radius: 8
                    color: Qt.alpha(appearance.primaryForeground,chosen?0.14:over?0.075:0)
                    border.color: Qt.alpha(appearance.primaryForeground,chosen?0.4:over?0.23:0)
                    Behavior on color { ColorAnimation { duration: Math.round(130 * appearance.motionScale) } }
                    Behavior on border.color { ColorAnimation { duration: Math.round(130 * appearance.motionScale) } }
                    HoverHandler { id:eventHover; cursorShape: page.available ? Qt.PointingHandCursor : Qt.ArrowCursor }
                    TapHandler {
                        enabled: page.available
                        onTapped: { events.currentIndex=eventItem.index;page.live.select(eventItem.modelData.key) }
                    }
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin:10;anchors.rightMargin:10;spacing:12
                        Caption { Layout.fillWidth:false;Layout.preferredWidth:66*appearance.fontScale; text:eventItem.modelData.time }
                        Caption {
                            Layout.fillWidth:false;Layout.preferredWidth:78*appearance.fontScale
                            text: page.label(eventItem.modelData.label)
                            color: eventItem.modelData.kind===3 ? appearance.palette.warning : appearance.primaryForeground
                        }
                        Caption {
                            objectName: "activityFile"+eventItem.index
                            text:eventItem.modelData.title; elide:Text.ElideMiddle; color:appearance.palette.text
                        }
                        Caption {
                            Layout.fillWidth:false;Layout.preferredWidth:156*appearance.fontScale
                            text:eventItem.modelData.size;horizontalAlignment:Text.AlignRight
                        }
                    }
                }
                Column {
                    visible: !events.count
                    anchors.centerIn: parent; width: parent.width-32; spacing: 11
                    LineIcon {
                        name:"pulse"; ink:appearance.primaryForeground; anchors.horizontalCenter:parent.horizontalCenter
                        width:30;height:30; visible: events.height>100
                    }
                    Text {
                        width:parent.width; horizontalAlignment: Text.AlignHCenter
                        color:appearance.palette.muted; font.pixelSize:page.fontSize; wrapMode:Text.Wrap
                        text:page.label(page.info.observing ? "正在等待文件变化…" : page.info.count ? "筛选范围内没有变化"
                            : page.info.files>=0 ? "观察期间未检测到文件变化" : "选择目录并确认后，这里会显示文件变化。")
                    }
                }
            }
        }
    }
    Caption {
        objectName: "activityMessage"
        visible: page.info.owners.length>0 || (page.compact && page.info.files>=0)
        text: page.info.owners.length ? page.label("当前占用进程")+"   "+page.info.owners.join("    ·    ")
            : page.label("当前文件")+"  "+page.info.files+"     ·     "+page.label("已跳过")+"  "+page.info.omitted
        color: page.info.owners.length ? appearance.primaryForeground : appearance.palette.muted
    }
    RowLayout {
        spacing: 8
        Caption {
            text: page.label(page.info.help); wrapMode: Text.Wrap
            font.pixelSize: Math.round(12 * appearance.fontScale)
        }
        Action {
            objectName: "activityExclusions"
            quiet:true; text:"排除项"; iconName:page.compact?"":"settings"
            onClicked:page.exclusionsRequested()
            DarkTip { visible: parent.hovered; text: page.label("转到扫描规则，当前观察结果将清空。") }
        }
    }
}
