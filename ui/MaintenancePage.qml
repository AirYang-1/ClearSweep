import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id:page
    spacing:13
    readonly property bool keywordMode: backend.maintenanceMode===5
    readonly property bool catalogMode: backend.maintenanceMode===7
    readonly property bool desktopMode: catalogMode || backend.maintenanceMode===1 || backend.maintenanceMode===2
    readonly property bool compactShell: desktopMode && width < 690 * appearance.fontScale
    property bool registrySearch: backend.keywordRequest.kind==="registry"
    property string fileScope: backend.keywordRequest.kind==="file" ? backend.keywordRequest.scope : ""
    property string registryScope: backend.keywordRequest.kind==="registry" ? backend.keywordRequest.scope : "HKCU\\Software"
    property string registryView: backend.keywordRequest.view || "Registry64"
    readonly property string searchScope: registrySearch ? registryScope : fileScope
    readonly property bool canSearch: !backend.busy && !!keywordInput.text.trim() && !!searchScope.trim()
    readonly property bool searchChanged: keywordMode && !!backend.keywordRequest.kind
        && (backend.keywordRequest.kind !== (registrySearch ? "registry" : "file")
            || backend.keywordRequest.scope !== searchScope.trim()
            || backend.keywordRequest.query !== keywordInput.text.trim()
            || (registrySearch && backend.keywordRequest.view !== registryView))

    function label(text) { return appearance.localized(text, appearance.language) }
    function evidence(text) { return appearance.localizedMaintenance(text || "", appearance.language) }
    function emptyMessage() {
        if (backend.busy)
            return appearance.localizedStatus(backend.status, appearance.language)
        if (searchChanged)
            return label(canSearch ? "查找条件已更改，请重新查找。" : "输入范围和关键词后开始查找")
        if (!backend.maintenanceMessage)
            return label(keywordMode ? "输入范围和关键词后开始查找" : "点击「开始扫描」查找候选")
        if (keywordMode && backend.maintenanceNotice)
            return appearance.localizedStatus(backend.maintenanceNotice, appearance.language)
        if (backend.maintenanceDiagnosticCount && !backend.maintenanceDiagnostics)
            return label("没有可处理的项目")
        return appearance.localizedStatus(backend.maintenanceMessage, appearance.language)
    }

    function runKeywordSearch() {
        if (keywordMode && canSearch)
            backend.startKeywordSearch(registrySearch?"registry":"file",searchScope,keywordInput.text,registryView)
    }

    Connections {
        target:backend
        function onKeywordDirectoryChosen(path) { page.fileScope=path }
        function onKeywordRefreshRequested() { page.runKeywordSearch() }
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
            color:Qt.alpha(appearance.palette.overlay, 0.067)
            border.color:parent.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay, 0.157)
        }
        onAccepted:page.runKeywordSearch()
    }

    RowLayout {
        Layout.fillWidth:true
        visible:backend.maintenanceMode!==4
        spacing:8
        GlassButton {objectName:"shellMenuScanTab";visible:page.desktopMode;text:page.compactShell?"菜单":"右键菜单";selected:backend.maintenanceMode===1;quiet:!selected;enabled:!backend.busy;onClicked:backend.openMaintenance(1)}
        GlassButton {objectName:"computerIconsTab";visible:page.desktopMode;text:page.compactShell?"图标":"此电脑图标";selected:backend.maintenanceMode===2;quiet:!selected;enabled:!backend.busy;onClicked:backend.openMaintenance(2)}
        GlassButton {objectName:"shellSourcesTab";visible:page.desktopMode;text:"发送到与扩展";selected:page.catalogMode;quiet:!selected;enabled:!backend.busy;onClicked:backend.openMaintenance(7)}
        Text {
            visible:!page.desktopMode
            text:page.label(["核对卸载后留下的历史安装目录","","","查看设备关联并备份选定驱动包","","按名称或路径查找文件、目录和注册表登记","核对目标文件已丢失的 App Paths 登记",""][backend.maintenanceMode])
            color:appearance.palette.muted;font.pixelSize:Math.round(13 * appearance.fontScale);wrapMode:Text.Wrap
            Layout.fillWidth:true
        }
        Item {visible:page.desktopMode;Layout.fillWidth:true}
        GlassButton {
            objectName:"maintenanceScan";visible:!page.keywordMode
            text:appearance.localized("开始扫描", appearance.language);iconName:page.compactShell?"":"search";primary:true
            enabled:!backend.busy;onClicked:backend.scanMaintenance()
        }
    }
    Loader {
        active:page.catalogMode; visible:active
        Layout.fillWidth:true; Layout.fillHeight:true
        sourceComponent:ShellCatalogPage {}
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
                    placeholderText:page.label(page.registrySearch?"输入 HKCU 或 HKLM 下的完整键路径":"选择或输入要查找的目录")
                    Accessible.name:page.label("查找范围")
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
                    Component.onCompleted: text=backend.keywordRequest.query || ""
                    maximumLength:160
                    placeholderText:page.label(page.registrySearch?"输入键名、数值名或键路径":"输入文件名、目录名或路径")
                    Accessible.name:page.label("查找关键词")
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
    GlassTabBar {
        objectName:"maintenanceFilters"
        visible:backend.maintenanceMode!==4&&!page.keywordMode&&!page.catalogMode&&backend.maintenanceDiagnosticCount>0
        Layout.fillWidth:true
        spacing:7
        GlassButton {
            objectName:"maintenanceActionable"
            text:page.label("可处理")+" · "+backend.maintenanceActionCount
            selected:!backend.maintenanceDiagnostics;quiet:true;selectionRail:true;implicitHeight:34
            onClicked:backend.showMaintenanceDiagnostics(false)
        }
        GlassButton {
            objectName:"maintenanceDiagnostics"
            text:page.label("诊断")+" · "+backend.maintenanceDiagnosticCount
            selected:backend.maintenanceDiagnostics;quiet:true;selectionRail:true;implicitHeight:34
            onClicked:backend.showMaintenanceDiagnostics(true)
        }
        Item {Layout.fillWidth:true}
    }

    GlassPanel {
        visible:backend.maintenanceMode!==4&&!page.catalogMode
        Layout.fillWidth:true
        Layout.fillHeight:true
        ListView {
            id:results
            objectName:"maintenanceResults"
            anchors.fill:parent
            anchors.margins:9
            clip:true
            spacing:4
            model:page.searchChanged ? [] : backend.maintenanceRows
            ScrollBar.vertical:ScrollBar {}
            delegate:Rectangle {
                id:entry
                required property var modelData
                required property int index
                width:ListView.view.width
                height:Math.max(84, rowContent.implicitHeight+24)
                radius:12
                color:rowHover.hovered?Qt.alpha(appearance.palette.overlay, 0.082):Qt.alpha(appearance.palette.overlay, 0.031)

                RowLayout {
                    id:rowContent
                    anchors.fill:parent
                    anchors.margins:12
                    spacing:13
                    LineIcon {
                        name:entry.modelData.canReview||entry.modelData.directory?"folder":"layers"
                        Layout.preferredWidth:19;Layout.preferredHeight:19
                        ink:appearance.primaryForeground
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
                            objectName:"maintenanceRowScope"
                            text:page.label(entry.modelData.kind)+" · "+page.evidence(entry.modelData.scope)
                                +(entry.modelData.ownerName?" · "+page.label("关联")+" "+entry.modelData.ownerName:"")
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
                    text:entry.modelData.path+(entry.modelData.reason?"\n\n"+page.evidence(entry.modelData.reason):"")
                }
            }
            Text {
                anchors.centerIn:parent
                width:parent.width-28
                horizontalAlignment:Text.AlignHCenter
                wrapMode:Text.Wrap
                objectName:"maintenanceEmpty"
                visible:results.count===0 && !backend.scanActive
                textFormat:Text.PlainText
                color:appearance.palette.muted
                font.pixelSize:Math.round(13 * appearance.fontScale)
                text:page.emptyMessage()
            }
        }
    }
    Text {
        objectName:"maintenanceNotice"
        visible:page.keywordMode && !!backend.maintenanceNotice && results.count>0
        Layout.fillWidth:true
        color:appearance.palette.warning
        font.pixelSize:Math.round(12 * appearance.fontScale)
        text:appearance.localizedStatus(backend.maintenanceNotice, appearance.language)
        textFormat:Text.PlainText
        wrapMode:Text.Wrap
    }
    Text {
        visible:backend.maintenanceMode!==4&&!page.catalogMode&&(!page.keywordMode||(!backend.maintenanceMessage&&!backend.busy))
        Layout.fillWidth:true
        color:appearance.palette.muted
        font.pixelSize:Math.round(12 * appearance.fontScale)
        text:page.label(page.keywordMode
             ? (page.registrySearch?"查找键和数值的名称。":"搜索子目录和文件名称，可用路径缩小匹配范围。")
             :backend.maintenanceMode===0
             ?"历史记录只用于定位目录，审阅时会重新核对归属。"
             :backend.maintenanceMode===3?"驱动包可备份。「未关联」也可能供当前断开的设备使用。"
             :"在诊断详情中可以核对原因和复制登记信息。")
        wrapMode:Text.Wrap
    }
    GlassPanel {
        visible:backend.maintenanceMode===4
        Layout.fillWidth:true;Layout.alignment:Qt.AlignTop;implicitHeight:Math.max(216, tools.implicitHeight+36)
        ColumnLayout {
            id:tools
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
                        Text {objectName:"systemToolTitle"+index;text:page.label(modelData[0]);color:appearance.palette.text;font.pixelSize:Math.round(15 * appearance.fontScale)}
                        Text {text:page.label(modelData[1]);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale);wrapMode:Text.Wrap;Layout.fillWidth:true}
                    }
                    GlassButton {objectName:"systemToolOpen"+index;text:page.label("打开");onClicked:backend.openSystemTool(index)}
                }
            }
            Item {Layout.fillHeight:true}
        }
    }
}
