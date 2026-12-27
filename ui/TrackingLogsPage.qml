import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassPanel {
    id: library
    objectName: "trackingLogLibrary"
    readonly property var logs: backend.trackingLogs
    readonly property var items: logs.model
    readonly property bool compact: width<770*appearance.fontScale
    readonly property bool ready: !logs.busy && !backend.busy && !backend.uninstallQueue.running
    function label(key) { return appearance.localized(key, appearance.language) }
    function filter(conflicts, number) {
        logs.filter(query.text,conflicts,number)
        listing.positionViewAtBeginning()
    }
    component Caption: Text {
        color: appearance.palette.muted; textFormat: Text.PlainText
        font.pixelSize: Math.round(13*appearance.fontScale)
        elide: Text.ElideMiddle; Layout.fillWidth: true; Layout.minimumWidth: 0
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: library.compact?14:19; spacing: 10
        RowLayout {
            Layout.fillWidth: true; spacing: 9
            GlassButton {
                objectName: "trackingLogBack"; iconName: "previous"; implicitWidth: 35; implicitHeight: 35
                Accessible.name: library.label("返回"); enabled: !library.logs.busy
                onClicked: library.logs.back()
            }
            Caption {
                text: library.label(library.items.view?(library.items.sources>1?"合并审阅":"会话详情"):"跟踪日志库")
                font.pixelSize: Math.round(17*appearance.fontScale); font.weight: Font.DemiBold
                color: appearance.palette.text
            }
            GlassButton {
                objectName: "trackingClearImports"; text: "清空预览"
                visible: !library.items.view && library.items.hasImports
                quiet: true; implicitHeight: 36; enabled: library.ready; onClicked: library.logs.clearImports()
            }
            GlassButton {
                objectName: "trackingImport"; text: "导入预览"; iconName: library.compact?"":"file"
                visible: !library.items.view; implicitHeight: 36; enabled: library.ready; onClicked: library.logs.chooseImport()
            }
            GlassButton {
                objectName: "trackingSources"; text: "会话来源"; iconName: library.compact?"":"info"
                visible: library.items.view; implicitHeight: 36; enabled: library.ready; onClicked: library.logs.sources()
            }
            GlassButton {
                objectName: "trackingExport"; text: "导出日志"; iconName: library.compact?"":"export"
                visible: library.items.view; implicitHeight: 36; primary: true; enabled: library.ready
                onClicked: library.logs.chooseExport()
            }
        }
        Caption {
            wrapMode: Text.Wrap
            text: library.items.view ?
                  library.label("%1 份会话 · %2 个冲突对象。点击条目核对每次观察。").arg(library.items.sources).arg(library.items.conflicts) :
                  library.label("选择多份记录合并审阅。导入只用于预览，离开日志库后清空。")
        }
        Caption {
            objectName: "trackingLogWarning"; visible: !!text
            color: appearance.palette.warning; wrapMode: Text.WrapAnywhere; maximumLineCount: 3
            text: [library.label(library.logs.error),
                   library.items.collisions?library.label("会话编号重复，记录按来源分开保留。"):"",
                   library.items.skipped?library.label("跳过 %1 份无法核对的日志。").arg(library.items.skipped):"",
                   library.items.limited?library.label("已达查找上限，可单独导入旧日志预览。"):""].filter(Boolean).join("  ")
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            TextField {
                id: query; objectName: "trackingLogSearch"
                Layout.fillWidth: true; Layout.minimumWidth: 40
                implicitHeight: 38; leftPadding: 36; rightPadding: 10; maximumLength: 128
                placeholderText: library.label(library.items.view?"按文件、路径或软件名搜索":"软件、路径、日期或会话编号")
                Accessible.name: placeholderText; selectByMouse: true
                text: library.items.query
                color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
                onTextEdited: library.filter(library.items.conflictsOnly,1)
                background: Rectangle {
                    color: Qt.alpha(appearance.palette.overlay,.065); radius: 9
                    border.color: query.activeFocus?appearance.primaryForeground:appearance.palette.line
                    LineIcon {name: "search";ink: appearance.palette.muted;x: 10;anchors.verticalCenter: parent.verticalCenter}
                }
            }
            GlassButton {
                objectName: "trackingConflicts"; visible: library.items.view && library.items.sources>1
                text: "仅看冲突"; selected: library.items.conflictsOnly
                Accessible.role: Accessible.CheckBox; Accessible.checked: selected
                implicitHeight: 38; onClicked: library.filter(!selected,1)
            }
            GlassButton {
                objectName: "trackingMerge"; visible: !library.items.view
                text: library.label(library.items.selected>1?"合并审阅":"查看所选")+"  ·  "+library.items.selected
                implicitHeight: 38; primary: true; enabled: library.ready && library.items.selected>0
                onClicked: library.logs.inspect("")
            }
        }
        ListView {
            id: listing; objectName: "trackingLogList"
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
            model: library.items.rows
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property int index
                required property var modelData
                width: listing.width-10; height: Math.round(65*appearance.fontScale)
                radius: 10; color: row.modelData.selected ? Qt.alpha(appearance.accentColor,.13) :
                       Qt.alpha(appearance.palette.overlay,hover.hovered ? .09 : .04)
                Behavior on color { ColorAnimation { duration: Math.round(115*appearance.motionScale) } }
                HoverHandler { id: hover }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 9; spacing: 10
                    GlassCheckBox {
                        objectName: "trackingLogSelect_"+row.index
                        visible: !library.items.view; enabled: library.ready
                        Accessible.name: row.modelData.title || row.modelData.detail
                        checked: row.modelData.selected; implicitHeight: 36; implicitWidth: 26
                        onClicked: library.logs.toggle(row.modelData.key)
                    }
                    LineIcon {
                        visible: library.items.view; name: "layers"
                        ink: row.modelData.conflict?appearance.palette.warning:appearance.primaryForeground
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                        Caption {
                            text: row.modelData.title || library.label("仅登记")
                            color: appearance.palette.text; font.weight: Font.DemiBold
                        }
                        Caption { text: row.modelData.detail; font.pixelSize: Math.round(11*appearance.fontScale) }
                    }
                    ColumnLayout {
                        spacing: 3
                        Caption {
                            Layout.fillWidth: false; Layout.alignment: Qt.AlignRight
                            text: library.label(library.items.view ? (row.modelData.conflict?"记录冲突":row.modelData.change||"") :
                                               (row.modelData.external?"导入预览":"本机记录"))
                            color: row.modelData.conflict || row.modelData.external ? appearance.palette.warning : appearance.primaryForeground
                        }
                        Caption {
                            Layout.fillWidth: false; Layout.alignment: Qt.AlignRight
                            text: (row.modelData.partial?library.label("部分结果")+" · ":"")+
                                   library.label(library.items.view?"%1 条证据":"%1 条变化").arg(row.modelData.count)
                            font.pixelSize: Math.round(11*appearance.fontScale)
                        }
                    }
                    GlassButton {
                        objectName: "trackingLogOpen_"+row.index
                        text: library.compact?"":"查看"; iconName: library.compact?"next":""
                        Accessible.name: library.label("查看")+" "+row.modelData.title
                        implicitHeight: 34; enabled: library.ready
                        onClicked: library.items.view ? library.logs.detail(row.modelData.index) : library.logs.inspect(row.modelData.key)
                    }
                }
            }
            Caption {
                anchors.centerIn: parent; width: parent.width; horizontalAlignment: Text.AlignHCenter
                visible: !listing.count && !library.logs.busy
                text: library.label(library.items.view?"没有符合筛选条件的变化":library.items.query?"没有符合条件的会话":"尚无跟踪记录")
            }
            BusyIndicator { anchors.centerIn: parent; running: library.logs.busy }
        }
        RowLayout {
            Layout.fillWidth: true
            Caption { text: library.label("共 %1 项").arg(library.items.total) }
            GlassButton {
                objectName: "trackingOpenLocal"; text: "审阅、标注与续录"; iconName: "clock"; implicitHeight: 34
                visible: library.items.local; enabled: library.ready; onClicked: library.logs.openLocal()
            }
            GlassButton {
                objectName: "trackingLogPrevious"; visible: library.items.pages>1
                implicitWidth: 34; implicitHeight: 32; iconName: "previous"; Accessible.name: library.label("上一页")
                enabled: library.items.page>1; onClicked: library.filter(library.items.conflictsOnly,library.items.page-1)
            }
            Caption { visible: library.items.pages>1; Layout.fillWidth: false; text: library.items.page+" / "+library.items.pages }
            GlassButton {
                objectName: "trackingLogNext"; visible: library.items.pages>1
                implicitWidth: 34; implicitHeight: 32; iconName: "next"; Accessible.name: library.label("下一页")
                enabled: library.items.page<library.items.pages; onClicked: library.filter(library.items.conflictsOnly,library.items.page+1)
            }
        }
    }
}
