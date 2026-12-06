import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property var analysis
    property bool showingFiles: false
    property bool showingChanges: false
    spacing: 14
    Connections {
        target:page.analysis
        function onChanged(){if(page.analysis.busy)page.showingChanges=false}
    }

    RowLayout {
        Layout.fillWidth: true
        Text {
            text: appearance.localized("空间分析", appearance.language)
            color: appearance.palette.text
            font.pixelSize: Math.round(22 * appearance.fontScale)
            font.weight: Font.DemiBold
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            text: appearance.localized("上一级", appearance.language)
            enabled: page.analysis.canGoUp && !page.analysis.busy
            onClicked: page.analysis.up()
        }
        GlassButton {
            objectName: "spaceScanAction"
            text: page.analysis.stopping ? "正在停止…" : page.analysis.busy ? "取消扫描" : "选择盘或目录"
            iconName: page.analysis.busy ? "close" : "folder"
            primary: true
            enabled: !page.analysis.stopping
            onClicked: page.analysis.busy ? page.analysis.cancel() : page.analysis.choose()
        }
    }

    Text {
        Layout.fillWidth: true
        visible: !!page.analysis.path
        text: page.analysis.path
        elide: Text.ElideMiddle
        textFormat: Text.PlainText
        color: appearance.palette.text
        font.pixelSize: Math.round(14 * appearance.fontScale)
    }
    Text {
        Layout.fillWidth: true
        visible: !!page.analysis.path || page.analysis.status.startsWith("打开文件窗口")
        text: page.analysis.status
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        color: appearance.palette.muted
    }

    GlassTabBar {
        objectName:"spaceResultTabs"
        Layout.fillWidth: true
        spacing: 8
        GlassButton {
            text: appearance.localized("大目录", appearance.language)
            selected: !page.showingFiles && !page.showingChanges
            quiet: true; selectionRail: true
            onClicked: {page.showingFiles = false; page.showingChanges = false}
        }
        GlassButton {
            text: appearance.localized("大文件", appearance.language)
            selected: page.showingFiles && !page.showingChanges
            quiet: true; selectionRail: true
            onClicked: {page.showingFiles = true; page.showingChanges = false}
        }
        Item { Layout.fillWidth: true }
        GlassButton {
            objectName:"saveSnapshotAction"
            text:appearance.localized("保存基线", appearance.language)
            quiet:true
            enabled:page.analysis.canSnapshot
            onClicked:backend.saveSpaceSnapshot()
            DarkTip {visible:parent.hovered;text:appearance.localized("保存或覆盖该目录的本次快照", appearance.language)}
        }
        GlassButton {
            objectName:"compareSnapshotAction"
            text:appearance.localized("对比快照", appearance.language)
            selected:page.showingChanges
            quiet:true; selectionRail:true
            enabled:page.analysis.canSnapshot
            onClicked:{page.analysis.compareSnapshot(); page.showingChanges=true}
        }
    }

    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: entries
            objectName: "spaceResults"
            anchors.fill: parent
            anchors.margins: 8
            clip: true
            spacing: 3
            model: page.showingChanges ? page.analysis.changes : page.showingFiles ? page.analysis.files : page.analysis.directories
            onModelChanged: positionViewAtBeginning()
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property var modelData
                width: ListView.view.width - 8
                height: 67
                radius: 10
                color: Qt.alpha(appearance.palette.overlay, 0.047)
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: row.modelData.name
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            color: appearance.palette.text
                            font.pixelSize: Math.round(14 * appearance.fontScale)
                        }
                        Text {
                            Layout.fillWidth: true
                            text: row.modelData.path
                            elide: Text.ElideMiddle
                            textFormat: Text.PlainText
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                        }
                    }
                    Text {
                        Layout.preferredWidth: 88
                        text: row.modelData.size
                        horizontalAlignment: Text.AlignRight
                        color: appearance.palette.text
                    }
                    GlassButton {
                        visible: !page.showingFiles && !page.showingChanges
                        text: appearance.localized("查看下一级", appearance.language)
                        enabled: !page.analysis.busy
                        onClicked: page.analysis.scan(row.modelData.path)
                    }
                    GlassButton {
                        visible:page.showingFiles && !page.showingChanges
                        iconName:"info";implicitWidth:29;quiet:true
                        onClicked:backend.explainResult("磁盘大文件","文件大小 "+row.modelData.size+"。用途和能否移除取决于文件归属。")
                        DarkTip {visible:parent.hovered;text:appearance.localized("解释此项", appearance.language)}
                    }
                    GlassButton {
                        visible:page.showingFiles && !page.showingChanges
                        text:appearance.localized("移入回收站…", appearance.language)
                        quiet:true
                        enabled:!!row.modelData.modified && !page.analysis.busy && !page.analysis.cancelled && !backend.busy
                        onClicked:backend.recycleSpaceFile(row.modelData.path)
                    }
                    GlassButton {
                        text: appearance.localized("打开位置", appearance.language)
                        iconName: "folder"
                        quiet: true
                        onClicked: page.analysis.reveal(row.modelData.path)
                    }
                }
                HoverHandler { id: hover }
                DarkTip { visible: hover.hovered; text: row.modelData.path }
            }
            Text {
                anchors.centerIn: parent
                visible: !entries.count
                text: page.analysis.busy ? "正在统计文件大小…" :
                    page.analysis.path ? "当前视图暂无结果" : "选择目录后开始扫描"
                color: appearance.palette.muted
            }
        }
    }
}
