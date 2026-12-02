import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    spacing:13

    RowLayout {
        Layout.fillWidth:true
        spacing:16
        Text {
            text:["核对历史安装目录和目标程序已丢失的 App Paths 登记",
                  "右键菜单 · 查找目标程序已丢失的静态菜单项",
                  "此电脑图标 · 查找标识失效的图标登记",
                  "驱动包 · 查看设备关联并备份选定驱动包",
                  "Windows 维护"][backend.maintenanceMode]
            color:appearance.palette.muted
            font.pixelSize:Math.round(13 * appearance.fontScale)
            wrapMode:Text.Wrap
            Layout.fillWidth:true
        }
        GlassButton {
            objectName:"maintenanceChooseDirectory"
            visible:backend.maintenanceMode===0
            text:"指定目录…"
            iconName:"folder";quiet:true
            enabled:!backend.busy
            onClicked:backend.chooseResidualDirectory()
        }
        GlassButton {
            id:toolsAction
            objectName:"maintenanceTools"
            text:backend.maintenanceMode===0?"维护工具":"切换工具"
            iconName:"chevron";quiet:true
            enabled:!backend.busy
            onClicked:toolsMenu.open()
            Popup {
                id:toolsMenu
                x:toolsAction.width-width;y:toolsAction.height+4;width:170;padding:6
                focus:true
                closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutsideParent
                background:Rectangle {color:appearance.palette.panel;border.color:"#38FFFFFF";radius:12}
                contentItem:Column {
                    spacing:3
                    Repeater {
                        model:["返回卸载残留","右键菜单","此电脑图标","驱动包","Windows 维护"]
                        delegate:GlassButton {
                            required property int index
                            required property string modelData
                            objectName:"maintenanceMode"+index
                            width:parent.width;implicitHeight:34;alignLeft:true;quiet:!selected
                            visible:index!==0||backend.maintenanceMode!==0
                            text:modelData;selected:backend.maintenanceMode===index
                            onClicked:{backend.setMaintenanceMode(index);toolsMenu.close()}
                        }
                    }
                }
            }
        }
        GlassButton {
            objectName:"maintenanceScan"
            visible:backend.maintenanceMode!==4
            text:appearance.localized("开始扫描", appearance.language)
            iconName:"search"
            primary:true
            enabled:!backend.busy
            onClicked:backend.scanMaintenance()
        }
    }
    RowLayout {
        visible:backend.maintenanceMode!==4&&backend.maintenanceDiagnosticCount>0
        Layout.fillWidth:true
        spacing:7
        GlassButton {
            objectName:"maintenanceActionable"
            text:"可处理  "+backend.maintenanceActionCount
            selected:!backend.maintenanceDiagnostics;quiet:!selected;implicitHeight:34
            onClicked:backend.showMaintenanceDiagnostics(false)
        }
        GlassButton {
            objectName:"maintenanceDiagnostics"
            text:"诊断  "+backend.maintenanceDiagnosticCount
            selected:backend.maintenanceDiagnostics;quiet:!selected;implicitHeight:34
            onClicked:backend.showMaintenanceDiagnostics(true)
        }
        Item {Layout.fillWidth:true}
    }

    GlassPanel {
        visible:backend.maintenanceMode!==4
        Layout.fillWidth:true
        Layout.fillHeight:true
        ListView {
            id:results
            objectName:"maintenanceResults"
            anchors.fill:parent
            anchors.margins:9
            clip:true
            spacing:4
            model:backend.maintenanceRows
            ScrollBar.vertical:ScrollBar {}
            delegate:Rectangle {
                id:entry
                required property var modelData
                required property int index
                width:ListView.view.width
                height:84
                radius:12
                color:rowHover.hovered?"#15FFFFFF":"#08FFFFFF"

                RowLayout {
                    anchors.fill:parent
                    anchors.margins:12
                    spacing:13
                    LineIcon {
                        name:entry.modelData.canReview?"folder":"layers"
                        Layout.preferredWidth:19;Layout.preferredHeight:19
                        ink:appearance.accentColor
                    }
                    ColumnLayout {
                        Layout.fillWidth:true
                        Layout.minimumWidth:0
                        spacing:4
                        Text {
                            text:entry.modelData.name;color:appearance.palette.text;font.pixelSize:Math.round(14 * appearance.fontScale)
                            textFormat:Text.PlainText;elide:Text.ElideRight
                            Layout.fillWidth:true
                        }
                        Text {
                            text:entry.modelData.target||entry.modelData.path
                            color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)
                            textFormat:Text.PlainText;elide:Text.ElideMiddle
                            Layout.fillWidth:true
                        }
                        Text {
                            text:entry.modelData.kind+" · "+entry.modelData.scope
                                +(entry.modelData.ownerName?" · 关联 "+entry.modelData.ownerName:"")
                            color:appearance.palette.muted;font.pixelSize:Math.round(11 * appearance.fontScale)
                            textFormat:Text.PlainText;elide:Text.ElideRight
                            Layout.fillWidth:true
                        }
                    }
                    GlassButton {
                        objectName:"maintenanceDetails"
                        iconName:"info";text:appearance.localized("详情",appearance.language);quiet:true
                        onClicked:backend.showMaintenanceDetails(entry.index)
                    }
                    GlassButton {
                        objectName:entry.modelData.canReview?"reviewHistory":"removeAppPath"
                        visible:entry.modelData.canReview||entry.modelData.canRemove||!!entry.modelData.canExport
                        enabled:!backend.busy
                        text:entry.modelData.canReview?"审阅目录":entry.modelData.canExport?"备份驱动…":"备份并移除…"
                        quiet:true
                        onClicked:backend.reviewMaintenanceRow(entry.index)
                    }
                }
                HoverHandler {id:rowHover}
                DarkTip {
                    visible:rowHover.hovered
                    text:entry.modelData.path+(entry.modelData.reason?"\n\n"+entry.modelData.reason:"")
                }
            }
            Text {
                anchors.centerIn:parent
                width:parent.width-28
                horizontalAlignment:Text.AlignHCenter
                wrapMode:Text.Wrap
                visible:results.count===0&&!backend.scanActive&&(!backend.maintenanceMessage||backend.maintenanceMessage!==backend.status)
                color:appearance.palette.muted
                font.pixelSize:Math.round(13 * appearance.fontScale)
                text:backend.busy?backend.status:backend.maintenanceMessage||"点击「开始扫描」查找候选"
            }
        }
    }
    Text {
        visible:backend.maintenanceMode!==4
        Layout.fillWidth:true
        color:appearance.palette.muted
        font.pixelSize:Math.round(12 * appearance.fontScale)
        text:backend.maintenanceMode===0
             ?"可扫描本机历史安装记录和 App Paths，也可指定要审阅的目录。"
             :backend.maintenanceMode===3?"驱动包可备份。「未关联」也可能供当前断开的设备使用。"
             :"在诊断详情中可以核对原因和复制登记信息。"
        wrapMode:Text.Wrap
    }
    GlassPanel {
        visible:backend.maintenanceMode===4
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:205
        ColumnLayout {
            anchors.fill:parent;anchors.margins:18;spacing:10
            Repeater {
                model:[["可选功能","打开 Windows 设置，检查可选组件"],["存储设置","查看更新缓存等由 Windows 管理的临时文件"],
                       ["搜索索引","在「索引选项 → 高级」中查看或重建索引"]]
                delegate:RowLayout {
                    required property int index
                    required property var modelData
                    Layout.fillWidth:true
                    ColumnLayout {
                        Layout.fillWidth:true
                        Text {text:modelData[0];color:appearance.palette.text;font.pixelSize:Math.round(15 * appearance.fontScale)}
                        Text {text:modelData[1];color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale);wrapMode:Text.Wrap;Layout.fillWidth:true}
                    }
                    GlassButton {text:appearance.localized("打开", appearance.language);onClicked:backend.openSystemTool(index)}
                }
            }
            Item {Layout.fillHeight:true}
        }
    }
}
