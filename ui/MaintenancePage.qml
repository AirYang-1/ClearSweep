import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id:page
    spacing:13
    readonly property bool keywordMode: backend.maintenanceMode===5
    property bool registrySearch: backend.keywordRequest.kind==="registry"
    property string fileScope: backend.keywordRequest.kind==="file" ? backend.keywordRequest.scope : ""
    property string registryScope: backend.keywordRequest.kind==="registry" ? backend.keywordRequest.scope : "HKCU\\Software"
    property string registryView: backend.keywordRequest.view || "Registry64"
    readonly property string searchScope: registrySearch ? registryScope : fileScope
    readonly property bool canSearch: !backend.busy && !!keywordInput.text.trim() && !!searchScope.trim()

    function runKeywordSearch() {
        if (keywordMode && canSearch)
            backend.startKeywordSearch(registrySearch?"registry":"file",searchScope,keywordInput.text,registryView)
    }

    Connections {
        target:backend
        function onKeywordDirectoryChosen(path) { page.fileScope=path }
    }

    component SearchField: TextField {
        Layout.fillWidth:true
        Layout.minimumWidth:0
        implicitHeight:39
        font.pixelSize:Math.round(13 * appearance.fontScale)
        color:appearance.palette.text
        placeholderTextColor:appearance.palette.muted
        selectByMouse:true
        enabled:!backend.busy
        background:Rectangle {
            radius:9
            color:"#11FFFFFF"
            border.color:parent.activeFocus ? appearance.accentColor : "#28FFFFFF"
        }
        onAccepted:page.runKeywordSearch()
    }

    RowLayout {
        id:toolRow
        Layout.fillWidth:true
        spacing:12
        Text {
            visible:backend.maintenanceMode!==0||toolRow.width>=680
            text:["核对历史安装目录和目标程序已丢失的 App Paths 登记",
                  "右键菜单 · 查找目标程序已丢失的静态菜单项",
                  "此电脑图标 · 查找标识失效的图标登记",
                  "驱动包 · 查看设备关联并备份选定驱动包",
                  "Windows 维护",
                  "按名称或路径查找文件、目录和注册表登记"][backend.maintenanceMode]
            color:appearance.palette.muted
            font.pixelSize:Math.round(13 * appearance.fontScale)
            wrapMode:Text.Wrap
            Layout.fillWidth:true
        }
        Item {visible:backend.maintenanceMode===0&&toolRow.width<680;Layout.fillWidth:true}
        GlassButton {
            objectName:"maintenanceChooseDirectory"
            visible:backend.maintenanceMode===0
            text:"指定目录…"
            iconName:"folder";quiet:true
            enabled:!backend.busy
            onClicked:backend.chooseResidualDirectory()
        }
        GlassButton {
            objectName:"maintenanceKeywordSearch"
            visible:backend.maintenanceMode===0
            text:"关键词查找"
            iconName:"search";quiet:true
            enabled:!backend.busy
            onClicked:{backend.setMaintenanceMode(5);keywordInput.forceActiveFocus()}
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
                        model:["返回卸载残留","右键菜单","此电脑图标","驱动包","Windows 维护","关键词查找"]
                        delegate:GlassButton {
                            required property int index
                            required property string modelData
                            objectName:"maintenanceMode"+index
                            width:parent.width;implicitHeight:34;alignLeft:true;quiet:!selected
                            visible:index!==0||backend.maintenanceMode!==0
                            text:modelData;selected:backend.maintenanceMode===index
                            onClicked:{
                                backend.setMaintenanceMode(index)
                                toolsMenu.close()
                                if (index===5) keywordInput.forceActiveFocus()
                            }
                        }
                    }
                }
            }
        }
        GlassButton {
            objectName:"maintenanceScan"
            visible:backend.maintenanceMode!==4&&!page.keywordMode
            text:appearance.localized("开始扫描", appearance.language)
            iconName:"search"
            primary:true
            enabled:!backend.busy
            onClicked:backend.scanMaintenance()
        }
    }
    GlassPanel {
        visible:page.keywordMode
        Layout.fillWidth:true
        implicitHeight:searchForm.implicitHeight+24
        ColumnLayout {
            id:searchForm
            anchors.fill:parent;anchors.margins:12
            spacing:8
            RowLayout {
                spacing:6
                GlassButton {
                    objectName:"keywordFiles"
                    text:"文件与目录";implicitHeight:32
                    selected:!page.registrySearch;quiet:!selected;enabled:!backend.busy
                    onClicked:page.registrySearch=false
                }
                GlassButton {
                    objectName:"keywordRegistry"
                    text:"注册表";implicitHeight:32
                    selected:page.registrySearch;quiet:!selected;enabled:!backend.busy
                    onClicked:page.registrySearch=true
                }
                Item {Layout.fillWidth:true}
                Repeater {
                    model:[{name:"64 位", view:"Registry64"},{name:"32 位", view:"Registry32"}]
                    GlassButton {
                        required property var modelData
                        objectName:"keyword"+modelData.view
                        visible:page.registrySearch
                        text:modelData.name;implicitHeight:32
                        selected:page.registryView===modelData.view;quiet:!selected;enabled:!backend.busy
                        onClicked:page.registryView=modelData.view
                    }
                }
            }
            RowLayout {
                spacing:8
                SearchField {
                    objectName:"keywordScope"
                    text:page.searchScope
                    placeholderText:page.registrySearch?"输入 HKCU 或 HKLM 下的完整键路径":"选择或输入要查找的目录"
                    Accessible.name:"查找范围"
                    onTextEdited:if (page.registrySearch) page.registryScope=text; else page.fileScope=text
                }
                GlassButton {
                    objectName:"keywordChooseDirectory"
                    visible:!page.registrySearch
                    text:"选择目录…";iconName:"folder";implicitHeight:39;enabled:!backend.busy
                    onClicked:backend.chooseKeywordDirectory()
                }
            }
            RowLayout {
                spacing:8
                SearchField {
                    id:keywordInput
                    objectName:"keywordQuery"
                    text:backend.keywordRequest.query || ""
                    maximumLength:160
                    placeholderText:page.registrySearch?"输入键名、数值名或键路径":"输入文件名、目录名或路径"
                    Accessible.name:"查找关键词"
                }
                GlassButton {
                    objectName:"keywordStart"
                    text:"查找";iconName:"search";primary:true;implicitHeight:39
                    enabled:page.canSearch
                    onClicked:page.runKeywordSearch()
                }
            }
        }
    }
    RowLayout {
        visible:backend.maintenanceMode!==4&&!page.keywordMode&&backend.maintenanceDiagnosticCount>0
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
                        name:entry.modelData.canReview||entry.modelData.directory?"folder":"layers"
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
                        objectName:entry.modelData.searchReview?"reviewKeywordResult":entry.modelData.canReview?"reviewHistory":"removeAppPath"
                        visible:entry.modelData.canReview||entry.modelData.canRemove||!!entry.modelData.canExport||!!entry.modelData.searchReview
                        enabled:!backend.busy
                        text:entry.modelData.searchReview || (entry.modelData.canReview?"审阅目录":entry.modelData.canExport?"备份驱动…":"备份并移除…")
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
                visible:results.count===0&&!backend.scanActive&&(page.keywordMode||!backend.maintenanceMessage||backend.maintenanceMessage!==backend.status)
                color:appearance.palette.muted
                font.pixelSize:Math.round(13 * appearance.fontScale)
                text:page.keywordMode
                    ? (backend.maintenanceMessage ? "当前没有命中结果" : "输入范围和关键词后开始查找")
                    : backend.busy?backend.status:backend.maintenanceMessage||"点击「开始扫描」查找候选"
            }
        }
    }
    Text {
        visible:backend.maintenanceMode!==4&&(!page.keywordMode||(!backend.maintenanceMessage&&!backend.busy))
        Layout.fillWidth:true
        color:appearance.palette.muted
        font.pixelSize:Math.round(12 * appearance.fontScale)
        text:page.keywordMode
             ? (page.registrySearch?"查找键和数值的名称。":"搜索子目录和文件名称，可用路径缩小匹配范围。")
             :backend.maintenanceMode===0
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
