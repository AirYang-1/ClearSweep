import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import QtQuick.Effects
import "ui"

ApplicationWindow {
    id:win
    signal systemMoveRequested()
    property bool nativeWindowMoveEnabled:true
    property string settingsSection:"general"
    property bool recoveryRequested:false
    property bool appDetailsOpen:true
    readonly property bool usageView:backend.category===backend.usageCategory
    readonly property bool serviceDetailOpen: !!startupLoader.item && startupLoader.item.detailOpen
    readonly property int currentWorkspace:backend.page===6||backend.page===8||backend.page===9?0:backend.page
    readonly property string workspaceTitle:["软件管理","残留审阅","启动管理","设置","空间管理","操作与恢复","软件管理","系统工具","软件管理","软件管理"][backend.page]
    function uiText(value) { return appearance.localized(value, appearance.language) }
    function openRecords(recovery, currentApp) {
        recoveryRequested = recovery
        if (currentApp) backend.showSelectedAppHistory()
        else backend.navigate(5)
        if (historyLoader.item) {
            historyLoader.item.switchView(recovery)
            recoveryRequested = false
        }
    }
    function openFeatureSearch() {
        if (!backend.busy&&!confirmDialog.visible&&!errorDialog.visible&&!updateDialog.visible&&!assistantDialog.visible&&!informationDialog.visible&&!inventoryViewMenu.editing&&!backend.picker.active&&!reportDialog.visible&&!cliDialog.visible&&!familyDialog.visible&&!verificationDialog.visible&&!serviceDetailOpen&&!usageDialog.visible&&!vendorDialog.visible&&!backend.sources.packages.active&&!backend.entryReview.active)
            featureDialog.openSearch()
    }
    function openSettings(section) {
        settingsSection = section
        backend.navigate(3)
    }
    width:1380;height:860;minimumWidth:1120;minimumHeight:700
    visible:true;color:"transparent"
    title:"ClearSweep v" + backend.appVersion + " · " + win.uiText(backend.buildChannel)
        + (backend.buildRevision ? " · " + backend.buildRevision : "")
    onClosing: close => {
        close.accepted = backend.requestClose()
        if (!close.accepted && !backend.uninstallQueue.running && !closeGuard.visible)
            closeGuard.open()
    }
    onActiveChanged:if(active&&backend&&backend.page===5)backend.refreshRecoveryStatuses()
    flags:Qt.Window|Qt.FramelessWindowHint|Qt.NoDropShadowWindowHint
    font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(13 * appearance.fontScale)
    opacity:closeGuard.visible||confirmDialog.visible||errorDialog.visible||updateDialog.visible||assistantDialog.visible||informationDialog.visible||featureDialog.visible||inventoryViewMenu.editing||backend.picker.active||reportDialog.visible||cliDialog.visible||familyDialog.visible||verificationDialog.visible||serviceDetailOpen||usageDialog.visible||vendorDialog.visible||backend.sources.packages.active||backend.entryReview.active?1:appearance.windowOpacity
    readonly property color ink:appearance.palette.text
    readonly property color muted:appearance.palette.muted
    readonly property color accent:appearance.primaryForeground
    readonly property int sideWidth:width<1060?166:width<1200?180:195
    readonly property int inspectorWidth:width<1060?264:width<1200?292:322
    readonly property int motion:Math.round(180*appearance.motionScale)
    palette.window:appearance.palette.background;palette.base:appearance.palette.panel;palette.text:ink;palette.windowText:ink
    palette.button:appearance.palette.panel;palette.buttonText:ink;palette.highlight:appearance.primaryColor
    palette.highlightedText:appearance.primarySelectionText
    component SmallText:Text {color:win.muted;font.pixelSize:Math.round(12 * appearance.fontScale);textFormat:Text.PlainText}
    component TitleText:Text {color:win.ink;font.pixelSize:Math.round(22 * appearance.fontScale);font.weight:Font.DemiBold;textFormat:Text.PlainText}
    component Rule:Rectangle {implicitHeight:1;color:Qt.alpha(appearance.palette.overlay, 0.086)}
    component SlimBar:ScrollBar {width:7;background:Rectangle {color:"transparent"} contentItem:Rectangle {implicitWidth:4;radius:2;color:parent.pressed?Qt.alpha(win.accent,.8):parent.hovered?"#7B7385":"#46414E"}}
    component MetaRow:RowLayout {
        property string label:"";property string value:"";spacing:10
        SmallText {text:win.uiText(parent.label);Layout.preferredWidth:Math.max(72,implicitWidth)}
        Text {text:parent.value;color:win.ink;font.pixelSize:Math.round(12 * appearance.fontScale);textFormat:Text.PlainText;horizontalAlignment:Text.AlignRight;elide:Text.ElideMiddle;Layout.fillWidth:true;Layout.minimumWidth:0}
    }
    Rectangle {
        id:shell;anchors.fill:parent
        // Qt Quick's software renderer cannot draw the MultiEffect mask.
        readonly property bool masked: win.visibility!==Window.Maximized && GraphicsInfo.api!==GraphicsInfo.Software
        radius:masked?22:0
        color:Qt.alpha(appearance.palette.background,appearance.glassOpacity);border.width:0;clip:true
        antialiasing:true
        Item {
        id:shellContent;anchors.fill:parent
        layer.enabled:shell.masked
        layer.effect:MultiEffect {maskEnabled:true;maskSource:windowMask;maskThresholdMin:.5;maskSpreadAtMin:.5;autoPaddingEnabled:false}
        Image {
            id:wallpaper
            objectName:"desktopWallpaper"
            anchors.fill:parent;clip:true;asynchronous:true;cache:false;autoTransform:true
            source:appearance.wallpaperSource
            visible:status===Image.Ready
            property real reveal:status===Image.Ready?1:0
            Behavior on reveal {
                enabled:wallpaper.status===Image.Ready && appearance.motionScale>0
                NumberAnimation {duration:Math.round(190*appearance.motionScale);easing.type:Easing.OutCubic}
            }
            opacity:appearance.wallpaperStrength * reveal
            onStatusChanged:if(status===Image.Error)Qt.callLater(appearance.wallpaperLoadFailed,source.toString())
            fillMode:[Image.PreserveAspectCrop,Image.PreserveAspectFit,Image.Pad][appearance.wallpaperMode]
        }
        Rectangle {
            objectName:"wallpaperShade"
            anchors.fill:parent
            visible:wallpaper.visible && opacity>0
            color:appearance.palette.background
            opacity:appearance.wallpaperShade * wallpaper.reveal
        }
        Rectangle {
            anchors.fill:parent;visible:appearance.backdropEnabled
            gradient:Gradient {GradientStop {position:0;color:Qt.alpha(appearance.palette.overlay, 0.039)} GradientStop {position:.35;color:Qt.alpha(appearance.palette.overlay, 0.004)} GradientStop {position:1;color:"#04000000"}}
        }
        MouseArea {
            id:dragArea
            objectName:"windowDragArea"
            x:5;y:5;width:parent.width-10;height:72;z:20
            property point pressScreen
            property point pressWindow
            acceptedButtons:Qt.LeftButton
            containmentMask:QtObject {
                function contains(point: point): bool {
                    return ![commandActions, captionControls].some(item =>
                        item.visible && item.contains(dragArea.mapToItem(item, point)))
                }
            }
            onPressed:function(mouse){
                pressScreen=mapToGlobal(mouse.x,mouse.y);pressWindow=Qt.point(win.x,win.y)
                win.systemMoveRequested()
                if(win.nativeWindowMoveEnabled&&win.visibility===Window.Maximized)win.startSystemMove()
            }
            onPositionChanged:function(mouse){
                if(pressed&&win.nativeWindowMoveEnabled&&win.visibility!==Window.Maximized){
                    var screen=mapToGlobal(mouse.x,mouse.y)
                    win.x=Math.round(pressWindow.x+screen.x-pressScreen.x)
                    win.y=Math.round(pressWindow.y+screen.y-pressScreen.y)
                }
            }
            onDoubleClicked:win.visibility===Window.Maximized?win.showNormal():win.showMaximized()
        }
        Glow {x:sideWidth-210;y:-250;width:570;height:570;opacity:.12*appearance.glowLevel;tint:"#87828E";visible:opacity>0}
        Rectangle {
            id:sidebar;x:1;y:1;width:win.sideWidth-1;height:parent.height-2;color:Qt.alpha(appearance.palette.sidebar,.65)
            Rectangle {anchors.right:parent.right;width:1;height:parent.height;color:Qt.alpha(appearance.palette.overlay, 0.102)}
            Row {
                x:win.width<1060?17:25;y:27;spacing:10
                Canvas {width:31;height:35;anchors.verticalCenter:parent.verticalCenter;property color tint:appearance.primaryColor;onTintChanged:requestPaint();onPaint:{var c=getContext("2d");c.reset();c.clearRect(0,0,width,height);var g=c.createLinearGradient(0,0,31,35);g.addColorStop(0,"#ECE8F4");g.addColorStop(.4,tint);g.addColorStop(1,"#A59BAE");c.strokeStyle=g;c.lineWidth=6;c.lineCap="round";c.beginPath();c.arc(16,18,12,Math.PI*.25,Math.PI*1.75);c.stroke()}}
                Column {spacing:3;Text {text:"ClearSweep";font.pixelSize:win.width<1060?16:19;font.weight:Font.DemiBold;color:win.ink} SmallText {text:appearance.localized("桌面软件管理", appearance.language);font.pixelSize:Math.round(11 * appearance.fontScale)}}
            }
            SelectionRail {
                objectName:"workspaceSelectionRail"
                track:mainNav
                selectedItem: workspaceButtons.count ? workspaceButtons.itemAt(workspaceButtons.model.findIndex(entry=>entry.page===win.currentWorkspace)) : null
            }
            ColumnLayout {
                id:mainNav;x:17;y:win.height<760?90:108;width:parent.width-34;spacing:5
                Repeater {
                    id:workspaceButtons
                    model:[{label:"软件管理",icon:"apps",page:0},{label:"残留审阅",icon:"layers",page:1},
                           {label:"空间管理",icon:"disk",page:4},{label:"启动管理",icon:"power",page:2},
                           {label:"系统工具",icon:"chip",page:7},{label:"操作与恢复",icon:"clock",page:5}]
                    delegate:GlassButton {
                        required property var modelData
                        objectName:"navPage"+modelData.page
                        text:modelData.label;iconName:modelData.icon
                        selected:win.currentWorkspace===modelData.page
                        quiet:true;selectionRail:true;alignLeft:true;Layout.fillWidth:true;implicitHeight:win.height<760?38:42
                        onClicked:modelData.page===5?win.openRecords(false,false):backend.navigate(modelData.page)
                    }
                }
            }
            SelectionRail {
                objectName:"settingsWorkspaceSelectionRail"
                track:sideFooter
                selectedItem:backend.page===3?settingsNav:null
            }
            ColumnLayout {
                id:sideFooter
                anchors.left:parent.left;anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:18;spacing:9
                GlassButton {id:settingsNav;objectName:"navPage3";text:"设置";iconName:"settings";alignLeft:true;quiet:true;selectionRail:true;selected:backend.page===3;Layout.fillWidth:true;onClicked:win.openSettings("general")}
                ColumnLayout {
                    id:versionFooter
                    Layout.fillWidth:true
                    Layout.topMargin:3
                    Layout.leftMargin:5
                    Layout.rightMargin:5
                    spacing:0

                    Rule {Layout.fillWidth:true;Layout.bottomMargin:6}
                    RowLayout {
                        Layout.fillWidth:true
                        spacing:8
                        AbstractButton {
                            id:versionLink
                            objectName:"appVersionLabel"
                            Layout.alignment:Qt.AlignVCenter
                            text:"v"+backend.appVersion
                            implicitWidth:contentItem.implicitWidth
                            implicitHeight:28
                            padding:0
                            hoverEnabled:true
                            focusPolicy:Qt.StrongFocus
                            Accessible.name:appearance.localized("查看版本信息",appearance.language)+" "+text
                            onClicked:win.openSettings("about")
                            contentItem:SmallText {
                                text:versionLink.text;verticalAlignment:Text.AlignVCenter
                                color:versionLink.hovered||versionLink.visualFocus?win.accent:win.muted
                                font.weight:Font.Medium
                                font.underline:versionLink.hovered||versionLink.visualFocus
                            }
                            HoverHandler {cursorShape:Qt.PointingHandCursor}
                            DarkTip {visible:versionLink.hovered; text:win.title}
                        }
                        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                        AbstractButton {
                            id:updateLink
                            objectName:"updateAction"
                            Layout.alignment:Qt.AlignVCenter
                            readonly property color linkInk:!enabled?win.muted:backend.updates.version
                                ||hovered||visualFocus?win.accent:win.ink
                            text:win.uiText(backend.updates.checking?"检查中…":backend.updates.version?"下载更新":"检查更新")
                            font.pixelSize:Math.round(13 * appearance.fontScale)
                            font.weight:Font.Medium
                            implicitWidth:linkContent.implicitWidth
                            implicitHeight:28
                            hoverEnabled:true
                            focusPolicy:Qt.StrongFocus
                            enabled:!backend.updates.checking
                            onClicked:backend.updates.version?backend.updates.download():backend.updates.check()
                            contentItem:RowLayout {
                                id:linkContent
                                spacing:6
                                Text {
                                    text:updateLink.text;font.pixelSize:Math.round(13 * appearance.fontScale);font.weight:Font.Medium;color:updateLink.linkInk
                                    font.underline:updateLink.hovered||updateLink.visualFocus
                                    textFormat:Text.PlainText
                                }
                                LineIcon {
                                    name:backend.updates.version?"download":"refresh"
                                    Layout.preferredWidth:13;Layout.preferredHeight:13
                                    ink:updateLink.linkInk
                                }
                            }
                            HoverHandler {cursorShape:Qt.PointingHandCursor}
                            DarkTip {
                                visible:updateLink.hovered
                                text:appearance.localizedStatus(backend.updates.status||(backend.updates.version?"打开 GitHub 发布页":"检查 GitHub 最新版本"),appearance.language)
                            }
                        }
                    }
                    SmallText {
                        objectName:"updateFeedback"
                        visible:text!==""&&(backend.page!==3||win.settingsSection!=="about")
                        text:appearance.localizedStatus(backend.updates.sidebarStatus,appearance.language)
                        Layout.fillWidth:true;Layout.minimumWidth:0
                        font.pixelSize:Math.round(11 * appearance.fontScale);elide:Text.ElideRight
                    }
                    Row {
                        objectName:"localRunStatus"
                        Layout.fillWidth:true
                        Layout.topMargin:7
                        spacing:7
                        Rectangle {
                            width:6;height:6;radius:3;color:"#64D6A0"
                            anchors.verticalCenter:parent.verticalCenter
                        }
                        SmallText {text:appearance.localized("本地运行", appearance.language);font.pixelSize:Math.round(11 * appearance.fontScale)}
                        SmallText {
                            objectName:"developmentMark"
                            visible:backend.buildChannel!=="正式构建"
                            text:backend.buildChannel==="渠道未知"?"·  ?":"·  DEV"
                            font.pixelSize:Math.round(11 * appearance.fontScale)
                            color:win.accent
                            HoverHandler {id:channelHover}
                            DarkTip {visible:channelHover.hovered;text:win.title}
                        }
                    }
                }
            }
        }
        Item {
            id:workspace;x:win.sideWidth+25;y:14;width:parent.width-x-24;height:parent.height-y-36
            RowLayout {
                id:commandbar;x:0;y:0;width:parent.width-118;height:51;spacing:10
                SmallText {objectName:"workspaceCrumb";text:win.uiText("工作空间")+"  /  "+win.uiText(win.workspaceTitle);Layout.fillWidth:true;elide:Text.ElideRight}
                RowLayout {
                    id:commandActions
                    spacing:7
                    GlassButton {
                        objectName: "dueScanReminder"
                        visible: backend.scanPlan.due && !(backend.page===4 && backend.spaceSection===11)
                        text: win.width>=1080 ? "扫描提醒" : ""
                        Accessible.name: win.uiText("扫描提醒")
                        iconName: "clock"; implicitHeight: 35; sideInset: 10; selected: true
                        enabled: !backend.busy && !backend.picker.active && !backend.uninstallQueue.running
                        onClicked: backend.showScanPlan(true)
                        DarkTip { visible: parent.hovered; text: win.uiText("扫描提醒") + " · " + backend.scanPlan.settings.due }
                    }
                    GlassButton {
                        objectName:"featureSearchAction"
                        text:win.width>=1120?"找功能  ·  Ctrl+K":"找功能";iconName:"search"
                        quiet:true;implicitHeight:36
                        enabled:!backend.busy&&!confirmDialog.visible&&!errorDialog.visible&&!backend.picker.active
                        onClicked:win.openFeatureSearch()
                    }
                    GlassButton {objectName:"historyBackFromAppAction";visible:backend.page===5&&!!backend.historyAppName;text:"返回软件管理";iconName:"apps";quiet:true;onClicked:backend.navigate(0)}
                    GlassButton {objectName:"refreshAction";visible:backend.page!==3&&(backend.page!==8||(backend.trackingLogs.visible&&!backend.trackingLogs.model.view));iconName:"refresh";quiet:true;implicitWidth:37;enabled:!backend.busy&&!backend.trackingLogs.busy;onClicked:backend.refresh();DarkTip {visible:parent.hovered;text:appearance.localized("重新扫描 / F5", appearance.language)}}
                }
            }
            Rule {y:63;width:parent.width}
            Row {
                id:captionControls
                anchors.right:parent.right;y:5;spacing:2
                Repeater {
                    model:["minimize","maximize","close"]
                    delegate:Item {
                        required property string modelData;required property int index;width:34;height:29
                        objectName:"caption-" + modelData
                        Rectangle {anchors.fill:parent;radius:8;color:captionHover.hovered?(index===2?"#9F3E53":Qt.alpha(appearance.palette.overlay, 0.145)):"transparent"}
                        LineIcon {objectName:index===1?"maximizeGlyph":"captionGlyph";property string text:index===1&&win.visibility===Window.Maximized?"\uE923":"\uE922";anchors.centerIn:parent;width:14;height:14;name:index===1&&win.visibility===Window.Maximized?"restore":modelData;ink:win.ink}
                        HoverHandler {id:captionHover}
                        TapHandler {onTapped:index===0?win.showMinimized():index===1?(win.visibility===Window.Maximized?win.showNormal():win.showMaximized()):win.close()}
                        DarkTip {visible:captionHover.hovered;text:win.uiText(index===0?"最小化":index===1?"最大化 / 还原":"关闭")}
                    }
                }
            }
            Item {
                id:content;x:0;y:84;width:parent.width;height:parent.height-84
                property int currentPage:backend.page
                property int previousPage:currentPage
                readonly property var navigationOrder:[0,6,8,9,1,4,2,7,5,3]
                transform: MotionOffset { id: pageEnter; distance: 12 }
                opacity: pageEnter.opacityFactor
                onCurrentPageChanged: {
                    pageEnter.play(navigationOrder.indexOf(currentPage)>=navigationOrder.indexOf(previousPage)?1:-1)
                    previousPage=currentPage
                }
                ColumnLayout {
                    id:softwareHeader
                    readonly property bool compact: width < 855 * appearance.fontScale
                    readonly property bool narrow: width < 760 * appearance.fontScale
                    anchors.top:parent.top;anchors.left:parent.left;anchors.right:parent.right
                    spacing:12
                    visible:backend.page===0||backend.page===6||backend.page===8||backend.page===9
                    TitleText {text:appearance.localized("软件管理", appearance.language)}
                    GlassTabBar {
                        objectName:"softwareTabs";spacing:6
                        GlassButton {
                            objectName:backend.page===6?"historyBackAction":"installedAppsTab"
                            sideInset:softwareHeader.narrow?8:16
                            text:"已安装";iconName:softwareHeader.compact?"":"apps";selected:backend.page===0&&!backend.queuePage;quiet:true;selectionRail:true;implicitHeight:34
                            onClicked:if(backend.page!==0||backend.queuePage)backend.navigate(0);else searchBox.forceActiveFocus()
                        }
                        GlassButton {
                            objectName:"rescueAction";text:"卸载救援";iconName:softwareHeader.compact?"":"search";selected:backend.page===6
                            sideInset:softwareHeader.narrow?8:16
                            quiet:true;selectionRail:true;implicitHeight:34;onClicked:backend.navigate(6)
                        }
                        GlassButton {
                            objectName:"uninstallQueueTab"
                            sideInset:softwareHeader.narrow?8:16
                            text:win.uiText("卸载队列") + (backend.uninstallQueue.pendingCount ? " · " + backend.uninstallQueue.pendingCount : "")
                            iconName:softwareHeader.compact?"":"clock";selected:backend.queuePage;quiet:true;selectionRail:true;implicitHeight:34
                            onClicked:backend.openUninstallQueue()
                        }
                        GlassButton {
                            objectName:"installTrackingTab"
                            sideInset:softwareHeader.narrow?8:16
                            text:win.uiText(softwareHeader.narrow?"跟踪":"安装跟踪")+(backend.tracking.active?" ·":"")
                            Accessible.name:win.uiText("安装跟踪")
                            DarkTip {visible:parent.hovered&&softwareHeader.narrow;text:win.uiText("安装跟踪")}
                            iconName:softwareHeader.compact?"":"layers";selected:backend.page===8
                            quiet:true;selectionRail:true;implicitHeight:34;onClicked:backend.navigate(8)
                        }
                        GlassButton {
                            objectName:"softwareSourcesTab"
                            sideInset:softwareHeader.narrow?7:13
                            text:softwareHeader.narrow?"软件库":"软件来源"
                            iconName:softwareHeader.compact?"":"store";selected:backend.page===9
                            quiet:true;selectionRail:true;implicitHeight:34
                            enabled:!backend.busy&&!backend.uninstallQueue.running
                            onClicked:backend.openSources("library")
                            DarkTip {visible:parent.hovered;text:win.uiText("软件来源、装机清单和打开方式")}
                        }
                        Item {Layout.fillWidth:true}
                        InventoryViewMenu {
                            id: inventoryViewMenu
                            sideInset:softwareHeader.narrow?9:16
                            text: softwareHeader.narrow ? "" : win.uiText("视图")
                            Accessible.name: win.uiText("视图")
                            DarkTip {visible:inventoryViewMenu.hovered&&softwareHeader.narrow;text:win.uiText("视图")}
                            visible: backend.page === 0 && !backend.queuePage && backend.category !== 4
                        }
                        GlassButton {
                            id:queueSelectButton;objectName:"toggleQueueSelection"
                            sideInset:softwareHeader.narrow?9:16
                            visible:backend.page===0&&!backend.queuePage&&(backend.category!==4||backend.uninstallQueue.selecting)
                            readonly property string title:win.uiText(backend.uninstallQueue.selecting?"退出多选":"多选卸载")
                            text:softwareHeader.narrow?"":title;iconName:softwareHeader.narrow?(backend.uninstallQueue.selecting?"close":"check"):""
                            Accessible.name:title
                            DarkTip {visible:queueSelectButton.hovered&&softwareHeader.narrow;text:queueSelectButton.title}
                            quiet:true;implicitHeight:34;enabled:!backend.busy&&!backend.uninstallQueue.running
                            onClicked:backend.uninstallQueue.toggleSelection()
                        }
                    }
                }
                ColumnLayout {
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12;visible:backend.page===0&&!backend.queuePage;spacing:12
                    RowLayout {
                        Layout.fillWidth:true;spacing:7
                        TextField {
                            id:searchBox;objectName:"appSearch"
                            Layout.fillWidth:true;Layout.minimumWidth:112;implicitHeight:37
                            placeholderText:win.uiText(backend.crossCategoryApps?"跨分类搜索名称、发布者或路径":"搜索软件名称、发布者或路径")
                            Accessible.name:placeholderText
                            color:win.ink;placeholderTextColor:win.muted;leftPadding:34;rightPadding:text?33:10;selectByMouse:true
                            background:Rectangle {radius:9;color:Qt.alpha(appearance.palette.overlay, 0.082);border.color:searchBox.activeFocus?win.accent:Qt.alpha(appearance.palette.overlay, 0.196)}
                            LineIcon {x:10;anchors.verticalCenter:parent.verticalCenter;name:"search";width:16;height:16;ink:win.muted}
                            GlassButton {visible:!!searchBox.text;anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter;width:32;height:30;iconName:"close";quiet:true;onClicked:searchBox.clear()}
                            onTextChanged:backend.search(text)
                        }
                        ComboBox {
                            id:appCategory;objectName:"appCategory"
                            implicitWidth:Math.round(130*appearance.fontScale);implicitHeight:37;enabled:!backend.busy
                            model:backend.categoryItems;textRole:"label";Accessible.name:win.uiText("软件分类")
                            currentIndex:backend.categoryItems.findIndex(row=>row.category===backend.category)
                            background:Rectangle {radius:9;color:Qt.alpha(appearance.palette.overlay, 0.071);border.color:appCategory.visualFocus?win.accent:Qt.alpha(appearance.palette.overlay, 0.153)}
                            contentItem:SmallText {text:win.uiText(appCategory.displayText);elide:Text.ElideRight;color:win.ink;verticalAlignment:Text.AlignVCenter;leftPadding:10;rightPadding:22}
                            indicator:LineIcon {name:"chevron";width:12;height:12;x:appCategory.width-19;anchors.verticalCenter:parent.verticalCenter;ink:win.muted;rotation:appCategory.popup.visible?180:0;Behavior on rotation {NumberAnimation {duration:win.motion}}}
                            delegate:GlassMenuItem {
                                required property var modelData;required property int index
                                objectName:"categoryTab"+modelData.category
                                width:appCategory.width-10;height:35;text:modelData.label
                                highlighted:appCategory.highlightedIndex===index
                            }
                            popup:GlassPopup {
                                y:appCategory.height+5;width:appCategory.width;padding:5;implicitHeight:Math.min(contentItem.implicitHeight+10,330)
                                contentItem:ListView {clip:true;implicitHeight:contentHeight;model:appCategory.delegateModel;currentIndex:appCategory.highlightedIndex}
                            }
                            onActivated:backend.setCategory(model[currentIndex].category)
                        }
                        ComboBox {
                            id:sorter;objectName:"appSort";implicitWidth:Math.round(122*appearance.fontScale);implicitHeight:37
                            readonly property bool storeView:backend.category===4
                            readonly property bool byVersion:backend.sortMode===4||backend.sortMode===5
                            currentIndex:model.findIndex(choice=>choice.mode===backend.sortMode)
                            model:backend.sortOptions
                            textRole:"label"
                            Accessible.name:win.uiText("软件排序")
                            background:Rectangle {radius:9;color:Qt.alpha(appearance.palette.overlay, 0.071);border.color:sorter.visualFocus?win.accent:Qt.alpha(appearance.palette.overlay, 0.153)}
                            contentItem:SmallText {text:win.uiText(sorter.displayText);elide:Text.ElideRight;color:win.ink;verticalAlignment:Text.AlignVCenter;leftPadding:10;rightPadding:22}
                            indicator:LineIcon {name:"chevron";width:12;height:12;x:sorter.width-20;anchors.verticalCenter:parent.verticalCenter;ink:win.muted;rotation:sorter.popup.visible?180:0;Behavior on rotation {NumberAnimation {duration:win.motion}}}
                            delegate:GlassMenuItem {
                                required property var modelData
                                required property int index
                                objectName:"appSortMode"+modelData.mode
                                width:sorter.width-12
                                text:modelData.label
                                highlighted:sorter.highlightedIndex===index
                            }
                            popup:GlassPopup {
                                y:sorter.height+5;width:sorter.width;implicitHeight:contentItem.implicitHeight+12;padding:6
                                contentItem:ListView {clip:true;implicitHeight:contentHeight;model:sorter.delegateModel;currentIndex:sorter.highlightedIndex}
                            }
                            onActivated: index=>backend.sort(model[index].mode)
                            DarkTip {
                                visible:sorter.hovered&&sorter.byVersion&&!sorter.popup.visible
                                text:win.uiText("按本机版本号分段排序，缺失版本排在最后。")
                            }
                        }
                        GlassButton {
                            id:appExport;objectName:"appExport";text:softwareHeader.compact?"":"导出";iconName:"export";implicitHeight:37;enabled:!backend.busy
                            Accessible.name:win.uiText("导出")
                            DarkTip {visible:appExport.hovered&&softwareHeader.compact;text:win.uiText("导出")}
                            onClicked:appExportMenu.open()
                            GlassPopup {
                                id:appExportMenu
                                focus:true;closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
                                y:appExport.height+5;x:appExport.width-width;width:Math.round(174*appearance.fontScale);padding:5
                                contentItem:Column {
                                    GlassButton {objectName:"exportAction";text:"CSV 清单";width:parent.width;implicitHeight:34;quiet:true;alignLeft:true;onClicked:{appExportMenu.close();backend.export()}}
                                    GlassButton {objectName:"exportHtmlAction";text:"HTML 清单";width:parent.width;implicitHeight:34;quiet:true;alignLeft:true;onClicked:{appExportMenu.close();backend.exportAppsHtml()}}
                                    GlassButton {objectName:"inventoryCommandAction";text:"命令行用法";width:parent.width;implicitHeight:34;quiet:true;alignLeft:true;onClicked:{appExportMenu.close();cliDialog.open()}}
                                }
                            }
                        }
                        GlassButton {objectName:"toggleAppDetails";visible:!backend.uninstallQueue.selecting;text:win.appDetailsOpen?"收起详情":"显示详情";quiet:true;implicitHeight:37;onClicked:win.appDetailsOpen=!win.appDetailsOpen}
                    }
                    RowLayout {
                        Layout.fillWidth:true; spacing:10; visible:win.usageView
                        LineIcon {name:"clock"; ink:win.accent; implicitWidth:17; implicitHeight:17}
                        SmallText {
                            objectName:"usageSummary"; Layout.fillWidth:true; Layout.minimumWidth:0; elide:Text.ElideRight
                            color:usageDialog.stats.error?appearance.palette.warning:win.ink
                            text:usageDialog.stats.error ? win.uiText(usageDialog.stats.error)
                                : usageDialog.stats.running ? win.uiText("近 30 天 · 观察 %1 天 · %2 个有效样本").arg(usageDialog.stats.days).arg(usageDialog.stats.total)
                                : win.uiText("观察已关闭")
                        }
                        GlassButton {
                            objectName:"usageAction"; text:"本机使用观察"; iconName:"settings"; implicitHeight:32
                            primary:!usageDialog.stats.running; quiet:!primary; onClicked:usageDialog.open()
                        }
                    }
                    RowLayout {
                    Layout.fillWidth:true;Layout.fillHeight:true;spacing:13
                    ColumnLayout {
                        Layout.fillWidth:true;Layout.fillHeight:true;spacing:0
                        RowLayout {
                            Layout.fillWidth:true;Layout.leftMargin:26;Layout.rightMargin:17;Layout.bottomMargin:12;spacing:13
                            SmallText {text:appearance.localized("软件名称", appearance.language);Layout.fillWidth:true}
                            SmallText {objectName:"appVersionHeading";visible:appList.showVersion;text:appearance.localized("版本", appearance.language);Layout.preferredWidth:76;horizontalAlignment:Text.AlignRight}
                            SmallText {visible:appList.showSize;text:appearance.localized(sorter.storeView?"版本":"占用空间", appearance.language);Layout.preferredWidth:76;horizontalAlignment:Text.AlignRight}
                            SmallText {visible:appList.showDate;text:appearance.localized(sorter.storeView?"卸载状态":"安装 / 维护日期", appearance.language);Layout.preferredWidth:107;horizontalAlignment:Text.AlignRight;elide:Text.ElideRight}
                            Item {visible:appList.showRowActions;Layout.preferredWidth:64}
                        }
                        ListView {
                            id:appList;objectName:"applicationList";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:backend.apps
                            // Keep room for the icon, name, row actions and scrollbar even
                            // with the inspector open. Never persist responsive changes.
                            readonly property int columnSpace: width - 43 - 46 - (showRowActions ? 77 : 40) - Math.round(140 * appearance.fontScale)
                            readonly property bool showDate: (sorter.storeView || backend.appColumns.indexOf("date") >= 0)
                                && columnSpace >= 107 + 13
                            readonly property bool showSize: (sorter.storeView || backend.appColumns.indexOf("size") >= 0)
                                && columnSpace >= 76 + 13 + (showDate ? 120 : 0)
                            readonly property bool showPublisher: sorter.storeView || backend.appColumns.indexOf("publisher") >= 0
                            readonly property bool showVersion: !sorter.storeView && backend.appColumns.indexOf("version") >= 0
                                && columnSpace >= 76 + 13 + (showDate ? 120 : 0) + (showSize ? 89 : 0)
                            readonly property bool showRowActions: !backend.uninstallQueue.selecting
                            boundsBehavior:Flickable.StopAtBounds;reuseItems:true;spacing:2;ScrollBar.vertical:SlimBar {}
                            currentIndex:backend.apps.findIndex(row=>row.id===backend.selected.id)
                            keyNavigationEnabled:false
                            highlightMoveVelocity:-1
                            highlightMoveDuration:Math.round(245*appearance.motionScale)
                            highlightResizeVelocity:-1
                            highlightResizeDuration:win.motion
                            highlight:Item {
                                SelectionRow {
                                    objectName:"applicationSelection"
                                    anchors.fill:parent
                                    anchors.topMargin:appList.currentItem ? appList.currentItem.groupHeight : 0
                                    cornerRadius:15
                                    markerHeight:24
                                }
                            }
                            delegate:Item {
                                id:appRow;required property var modelData;width:ListView.view.width
                                readonly property int groupHeight: modelData.viewGroupTitle ? Math.round(28 * appearance.fontScale) : 0
                                readonly property bool showPath: backend.crossCategoryApps && !!modelData.location
                                height:groupHeight+(appearance.compactRows?52:65)+(showPath?Math.round(16*appearance.fontScale):0)
                                readonly property bool picked:backend.selected.id===modelData.id
                                Text {
                                    objectName:"appGroupHeading"
                                    visible:appRow.groupHeight>0
                                    x:26;width:parent.width-43;height:appRow.groupHeight
                                    text:appRow.modelData.viewGroupTitle==="未分组"?win.uiText("未分组"):appRow.modelData.viewGroupTitle||"";textFormat:Text.PlainText;elide:Text.ElideRight
                                    verticalAlignment:Text.AlignVCenter
                                    color:win.muted;font.weight:Font.DemiBold;font.pixelSize:Math.round(12*appearance.fontScale)
                                }
                                Item {
                                anchors.fill:parent;anchors.topMargin:appRow.groupHeight
                                Rectangle {anchors.fill:parent;anchors.margins:1;anchors.leftMargin:9;radius:14;color:!appRow.picked&&rowHover.hovered?Qt.alpha(appearance.palette.overlay,.05):"transparent";Behavior on color {ColorAnimation {duration:win.motion}}}
                                RowLayout {
                                    id:appRowLabels
                                    anchors.fill:parent;anchors.leftMargin:26;anchors.rightMargin:17;spacing:13
                                    property real pointerShift:rowHover.hovered?3:0
                                    transform:Translate {x:appRowLabels.pointerShift*appearance.motionScale}
                                    Behavior on pointerShift {NumberAnimation {duration:Math.round(160*appearance.motionScale);easing.type:Easing.BezierSpline;easing.bezierCurve:[.2,0,0,1,1,1]}}
                                    GlassCheckBox {
                                        objectName:"queuePick-"+appRow.modelData.id
                                        visible:backend.uninstallQueue.selecting
                                        Layout.preferredWidth:27
                                        Layout.preferredHeight:30
                                        enabled:!backend.busy&&backend.category!==2&&appRow.modelData.category==="apps"
                                            &&!appRow.modelData.readOnly&&!!appRow.modelData.command
                                            &&!!appRow.modelData.registryRevision&&!backend.uninstallQueue.queued[appRow.modelData.id]
                                        checked:!!backend.uninstallQueue.marked[appRow.modelData.id]
                                        Accessible.name:win.uiText("加入卸载队列")+" · "+appRow.modelData.name
                                        onClicked:backend.uninstallQueue.toggleApp(appRow.modelData.id)
                                    }
                                    Image {
                                        id:appRowIcon
                                        source:appRow.modelData.iconUrl||"";Layout.preferredWidth:33;Layout.preferredHeight:33
                                        sourceSize.width:48;sourceSize.height:48;fillMode:Image.PreserveAspectFit
                                        scale:1+.075*appearance.motionScale*appRowLabels.pointerShift/3
                                        LineIcon {anchors.centerIn:parent;width:19;height:19;visible:appRow.modelData.category==="store"&&appRowIcon.status!==Image.Ready;name:"store";ink:win.muted}
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredWidth:1;spacing:4
                                        Text {objectName:"appNameCell";text:appRow.modelData.name;color:win.ink;font.pixelSize:Math.round(14 * appearance.fontScale);textFormat:Text.PlainText;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0}
                                        SmallText {
                                            objectName:"appPublisherCell"
                                            visible:!!text
                                            textFormat:Text.PlainText
                                            text:sorter.byVersion
                                                ? [appList.showVersion || (sorter.storeView && appList.showSize) ? "" : appRow.modelData.listVersion,
                                                   appRow.modelData.listRegistration ? win.uiText("同名登记 %1").arg(appRow.modelData.listRegistration) : "",
                                                   backend.crossCategoryApps?win.uiText(appRow.modelData.listCategory):"",
                                                   appList.showPublisher?appRow.modelData.publisher:""].filter(Boolean).join(" · ")
                                                : appList.columnSpace < 120 && appRow.modelData.listDisambiguation
                                                ? [appRow.modelData.listDisambiguation, appList.showPublisher?appRow.modelData.publisher:""].filter(Boolean).join(" · ")
                                                : [backend.crossCategoryApps?win.uiText(appRow.modelData.listCategory):"",
                                                appList.showPublisher?appRow.modelData.listSubtitle||appRow.modelData.publisher:appRow.modelData.listDisambiguation||""].filter(Boolean).join(" · ")
                                            elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0;font.pixelSize:Math.round(12 * appearance.fontScale)
                                        }
                                        SmallText {
                                            objectName:"appLocationCell"
                                            visible:appRow.showPath
                                            text:appRow.modelData.location||""
                                            elide:Text.ElideMiddle;Layout.fillWidth:true;Layout.minimumWidth:0;font.pixelSize:Math.round(11*appearance.fontScale)
                                        }
                                    }
                                    SmallText {objectName:"appVersionCell";visible:appList.showVersion;text:appRow.modelData.listVersion;textFormat:Text.PlainText;Layout.preferredWidth:76;horizontalAlignment:Text.AlignRight;elide:Text.ElideRight}
                                    Text {objectName:"appSizeCell";visible:appList.showSize;text:sorter.storeView?appRow.modelData.listVersion:appRow.modelData.size;textFormat:Text.PlainText;color:win.ink;font.pixelSize:Math.round(12 * appearance.fontScale);Layout.preferredWidth:76;horizontalAlignment:Text.AlignRight;elide:Text.ElideRight}
                                    SmallText {
                                        objectName:"appDateCell";visible:appList.showDate
                                        text:sorter.storeView?win.uiText(appRow.modelData.readOnly?"系统中管理":"可卸载")
                                             :win.uiText(appRow.modelData.dateDisplay||appRow.modelData.date||"未提供")
                                        Layout.preferredWidth:107;horizontalAlignment:Text.AlignRight;elide:Text.ElideRight
                                    }
                                    RowLayout {
                                        visible:appList.showRowActions
                                        Layout.preferredWidth:64
                                        spacing:4
                                        Item {
                                            Layout.preferredWidth:30;Layout.preferredHeight:30
                                            GlassButton {
                                                id:rowFavorite;objectName:"appFavorite-"+appRow.modelData.id;anchors.fill:parent
                                                visible:appRow.modelData.listCanFavorite===true
                                                enabled:!backend.busy&&!backend.uninstallQueue.running
                                                selected:appRow.modelData.listFavorite===true
                                                iconName:selected?"star-filled":"star";quiet:true
                                                Accessible.name:win.uiText(selected?"取消收藏":"收藏")+" · "+appRow.modelData.name
                                                onClicked:backend.setAppFavorite(appRow.modelData.id,!selected)
                                                DarkTip {visible:rowFavorite.hovered;text:win.uiText(rowFavorite.selected?"取消收藏":"收藏")}
                                            }
                                        }
                                        Item {
                                            Layout.preferredWidth:30;Layout.preferredHeight:30
                                            GlassButton {
                                                id:rowUninstall;objectName:"appQuickUninstall-"+appRow.modelData.id;anchors.fill:parent
                                                visible:appRow.modelData.listCanUninstall===true
                                                enabled:!backend.busy&&!backend.uninstallQueue.running
                                                iconName:"trash";quiet:true
                                                Accessible.name:win.uiText("卸载")+" · "+appRow.modelData.name
                                                onClicked:backend.uninstallFromList(appRow.modelData.id)
                                                DarkTip {visible:rowUninstall.hovered;text:win.uiText("卸载此软件…")}
                                            }
                                        }
                                    }
                                }
                                Rectangle {x:27;anchors.bottom:parent.bottom;width:parent.width-45;height:1;color:appRow.picked?"transparent":Qt.alpha(appearance.palette.overlay, 0.043)}
                                HoverHandler {id:rowHover;cursorShape:Qt.PointingHandCursor}
                                TapHandler {enabled:!backend.uninstallQueue.selecting;onTapped:backend.select(appRow.modelData.id)}
                                DarkTip {
                                    visible:rowHover.hovered&&!rowFavorite.hovered&&!rowUninstall.hovered
                                    text:{
                                        const app = appRow.modelData
                                        if (!visible || appearance.language === "zh-CN") return app.listTooltip || app.name
                                        const date = win.uiText(app.dateDisplay || app.date || "未提供")
                                        const source = app.dateDisplaySource ? " · " + win.uiText(app.dateDisplaySource) : ""
                                        return [app.name, win.uiText(app.listCategory || ""), app.publisher,
                                                win.uiText("版本") + " · " + (app.version || "—"),
                                                win.uiText("日期") + " · " + date + source,
                                                app.location, app.source, app.view].filter(Boolean).join("\n")
                                    }
                                }
                                }
                            }
                            SmallText {
                                visible:appList.count===0&&!backend.busy;anchors.centerIn:parent
                                width:parent.width-42;wrapMode:Text.Wrap;horizontalAlignment:Text.AlignHCenter
                                text:win.uiText(!win.usageView || !!searchBox.text ? "没有找到匹配的软件"
                                    : !usageDialog.stats.running ? "请先启用本机使用观察。未观察到的软件保持未知。"
                                    : "暂无符合条件的软件。未观察到或样本不足时保持未知。")
                            }
                        }
                        Rule {Layout.fillWidth:true;Layout.topMargin:9;Layout.bottomMargin:10}
                        RowLayout {
                            Layout.fillWidth:true;spacing:12
                            SmallText {
                                text:backend.uninstallQueue.selecting
                                     ? win.uiText("已选 %1 项").arg(backend.uninstallQueue.markedCount)
                                     : win.uiText("显示 %1 / %2 项").arg(backend.visibleCount).arg(backend.categoryCount)
                            }
                            GlassButton {
                                visible:!win.usageView&&!backend.uninstallQueue.selecting&&(usageDialog.stats.enabled||usageDialog.stats.retry)
                                objectName:"usageIndicator";iconName:"clock";text:usageDialog.stateLabel
                                quiet:true;implicitHeight:28;sideInset:7;onClicked:usageDialog.open()
                                DarkTip {visible:parent.hovered;text:win.uiText("本机使用观察")}
                            }
                            SmallText {
                                visible:!backend.uninstallQueue.selecting
                                text:win.uiText(backend.dateHint);elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0
                                horizontalAlignment:Text.AlignRight;font.pixelSize:Math.round(11 * appearance.fontScale)
                            }
                            Item {visible:backend.uninstallQueue.selecting;Layout.fillWidth:true}
                            GlassButton {
                                objectName:"addToUninstallQueue"
                                visible:backend.uninstallQueue.selecting
                                text:"加入队列";primary:true;implicitHeight:32
                                enabled:backend.uninstallQueue.markedCount>0&&!backend.busy
                                onClicked:backend.uninstallQueue.addSelected()
                            }
                        }
                    }
                    GlassPanel {
                        id:inspector;objectName:"appInspector";visible:win.appDetailsOpen&&!backend.uninstallQueue.selecting
                        readonly property bool compact:height<560
                        readonly property bool dense:height<435
                        readonly property bool storeApp:backend.selected.category==="store"
                        readonly property bool canRemoveStore:storeApp&&!backend.selected.readOnly&&!!backend.selected.storeAccount
                        Layout.preferredWidth:win.inspectorWidth;Layout.fillHeight:true
                        ColumnLayout {
                            anchors.fill:parent;anchors.margins:inspector.dense?12:inspector.compact?16:23;spacing:0
                            SmallText {visible:!inspector.dense;text:appearance.localized("软件详情", appearance.language);font.pixelSize:Math.round(14 * appearance.fontScale);color:win.ink;Layout.bottomMargin:inspector.compact?16:25}
                            RowLayout {
                                Layout.fillWidth:true;spacing:13;Layout.bottomMargin:inspector.dense?10:18
                                property string shownIdentity:backend.selected.id||""
                                onShownIdentityChanged:if(shownIdentity) {identityMove.play(1); detailsMove.play(1); iconPop.restart()}
                                Image {
                                    id: detailIcon
                                    objectName:"detailIdentityIcon"
                                    source:backend.selected.iconUrl||"";Layout.preferredWidth:inspector.compact?45:57;Layout.preferredHeight:inspector.compact?45:57
                                    sourceSize.width:72;sourceSize.height:72;fillMode:Image.PreserveAspectFit
                                    LineIcon {anchors.centerIn:parent;width:26;height:26;visible:inspector.storeApp&&detailIcon.status!==Image.Ready;name:"store";ink:win.muted}
                                    property real pop:0
                                    scale:1+pop*appearance.motionScale
                                    opacity:1+Math.min(0,pop)*3*appearance.motionScale
                                    SequentialAnimation {
                                        id:iconPop
                                        NumberAnimation {target:detailIcon;property:"pop";from:-.12;to:.06;duration:Math.round(143*appearance.motionScale);easing.type:Easing.OutCubic}
                                        NumberAnimation {target:detailIcon;property:"pop";to:0;duration:Math.round(107*appearance.motionScale);easing.type:Easing.OutCubic}
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth:true;Layout.minimumWidth:0;spacing:6
                                    transform:MotionOffset {id:identityMove;distance:7;duration:210;fadeFrom:.42}
                                    opacity:identityMove.opacityFactor
                                    Text {id:identity;objectName:"detailIdentityName";text:backend.selected.name||win.uiText("选择一个软件");color:win.ink;font.pixelSize:inspector.compact?18:23;font.weight:Font.DemiBold;wrapMode:Text.Wrap;maximumLineCount:2;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0;DarkTip {visible:identityHover.hovered&&identity.truncated;text:identity.text} HoverHandler {id:identityHover}}
                                    SmallText {text:(backend.selected.version||"—")+" · "+(backend.selected.publisher||win.uiText("软件详情"));elide:Text.ElideRight;Layout.fillWidth:true}
                                }
                            }
                            ScrollView {
                                id:detailScroll;objectName:"detailMetadataScroll";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;ScrollBar.vertical:SlimBar {}
                                ColumnLayout {
                                    width:detailScroll.availableWidth;spacing:inspector.compact?12:18
                                    transform:MotionOffset {id:detailsMove;horizontal:false;distance:4}
                                    opacity:detailsMove.opacityFactor
                                    SmallText {
                                        objectName:"appUsageEvidence"
                                        Layout.fillWidth:true; Layout.minimumWidth:0; wrapMode:Text.Wrap
                                        visible:backend.selected.category==="apps" && (win.usageView||usageDialog.stats.enabled)
                                        readonly property var metric:usageDialog.stats.running && visible ? backend.usage.evidence(backend.selected.id||"") : null
                                        text:metric && metric.days ? win.uiText(metric.status)+" · "+win.uiText("自 %1 起").arg(metric.since)+"\n"
                                                +win.uiText("活跃 %1 / %2 天 · 样本 %3 / %4").arg(metric.active).arg(metric.days).arg(metric.hits).arg(metric.total)
                                            : win.uiText("使用情况未知")
                                        color:metric && metric.status==="低频使用" ? win.accent : win.muted
                                    }
                                    MetaRow {label:"版本";value:backend.selected.version||"—";Layout.fillWidth:true}
                                    MetaRow {visible:!inspector.storeApp;label:"估算大小";value:backend.selected.size||"—";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.measurement;label:"实测逻辑大小";value:backend.selected.measurement||"";Layout.fillWidth:true}
                                    MetaRow {visible:!inspector.storeApp;label:"安装器申报日期";value:backend.selected.reportedDate||win.uiText("未提供");Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.registryUpdated;label:"登记更新时间";value:backend.selected.registryUpdated||"";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.firstSeen;label:backend.selected.firstCatalog?"首次入库":"首次发现";value:backend.selected.firstSeen||"";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.versionChanged;label:"观察到版本变化";value:backend.selected.versionChanged||"";Layout.fillWidth:true}
                                    MetaRow {label:"登记来源";value:backend.selected.sharedUserRecord?win.uiText("用户共享登记"):backend.selected.view==="Registry32"?win.uiText("32 位注册表"):backend.selected.view==="Registry64"?win.uiText("64 位注册表"):inspector.storeApp?backend.selected.source||"Appx":"—";Layout.fillWidth:true}
                                    SmallText {
                                        objectName:"storeAppScope"
                                        visible:inspector.storeApp
                                        text:appearance.localized(backend.selected.storeReason||"可在 Windows 设置中管理。", appearance.language)
                                        Layout.fillWidth:true;Layout.minimumWidth:0;wrapMode:Text.Wrap
                                    }
                                    Rule {Layout.fillWidth:true;Layout.topMargin:8;Layout.bottomMargin:4}
                                    SmallText {text:appearance.localized("安装位置", appearance.language)}
                                    Rectangle {
                                        Layout.fillWidth:true;implicitHeight:locationText.implicitHeight+22;radius:12;color:Qt.alpha(appearance.palette.overlay, 0.047);border.color:Qt.alpha(appearance.palette.overlay, 0.098)
                                        Text {id:locationText;x:11;y:11;width:parent.width-22;text:backend.selected.location||win.uiText("软件未提供安装位置");color:win.muted;font.pixelSize:Math.round(12 * appearance.fontScale);textFormat:Text.PlainText;wrapMode:Text.WrapAnywhere;maximumLineCount:4;elide:Text.ElideMiddle}
                                        HoverHandler {id:locationHover}
                                        DarkTip {visible:locationHover.hovered&&!!backend.selected.location;text:backend.selected.location||""}
                                    }
                                }
                            }
                            RowLayout {
                                visible:!inspector.storeApp
                                Layout.fillWidth:true;Layout.topMargin:inspector.dense?8:16
                                Layout.bottomMargin:inspector.dense?5:inspector.compact?17:27;spacing:7
                                Repeater {
                                    model:[{label:"打开目录",icon:"folder",action:0},{label:"审阅残留",icon:"layers",action:1},{label:"复制命令",icon:"copy",action:2}]
                                    delegate:GlassButton {
                                        required property var modelData
                                        objectName:modelData.action===0?"folderAction":modelData.action===1?"scanAction":"copyCommandAction"
                                        Layout.fillWidth:true;implicitHeight:inspector.dense?50:62;implicitWidth:65;iconName:modelData.icon;text:modelData.label;stacked:true
                                        enabled:!backend.busy&&(modelData.action===0?!!backend.selected.location:modelData.action===1?!!backend.selected.id&&backend.selected.category!=="store":!!backend.selected.command)
                                        onClicked:modelData.action===0?backend.openFolder():modelData.action===1?backend.scan():backend.copyCommand()
                                        DarkTip {visible:parent.hovered;text:win.uiText(parent.modelData.label)}
                                    }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth:true;spacing:5
                                GlassButton {
                                    objectName:"selectedAppHistoryAction";text:"查看操作记录";iconName:"clock";quiet:true
                                    implicitHeight:34;Layout.fillWidth:true;enabled:!!backend.selected.id
                                    onClicked:win.openRecords(false,true)
                                }
                                GlassButton {
                                    id:moreApp;objectName:"moreAppActions";text:"更多操作";iconName:"chevron";quiet:true
                                    implicitHeight:34;enabled:!!backend.selected.id&&!backend.busy;onClicked:moreAppMenu.open()
                                    GlassPopup {
                                        id:moreAppMenu
                                        focus:true;closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
                                        x:moreApp.width-width;y:-implicitHeight-5;width:216;padding:5
                                        contentItem:Column {
                                            GlassButton {
                                                objectName:"measureAppAction";visible:!!backend.selected.location&&backend.selected.category!=="store"
                                                text:backend.selected.measurement?"重新计算目录大小":"计算目录大小";iconName:"disk";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.measureApp()}
                                            }
                                            GlassButton {
                                                objectName:"showHiddenListingAction";visible:!!backend.selected.listingHidden
                                                text:"恢复清单显示";iconName:"eye";alignLeft:true;quiet:true;width:206;implicitHeight:35
                                                onClicked:{moreAppMenu.close();backend.showSelectedListing()}
                                            }
                                            GlassButton {
                                                visible:!!backend.selected.registryLocation;text:"定位注册表";iconName:"list";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.openRegistry()}
                                            }
                                            GlassButton {
                                                objectName:"detailGuidesAction"; visible:!!backend.selected.id&&backend.selected.category!=="store"
                                                text:"厂商工具";iconName:"external";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();vendorDialog.present("details")}
                                            }
                                            GlassButton {
                                                objectName:"detailMsiAction";visible:!!backend.selected.msiProduct
                                                text:"MSI 诊断";iconName:"settings";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.openMsi("details")}
                                            }
                                            GlassButton {
                                                objectName:"detailFileLockAction";visible:!!backend.selected.id
                                                text:"文件占用";iconName:"search";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.openLocks("app")}
                                            }
                                            GlassButton {
                                                visible:!!backend.selected.productWebsite;text:"打开登记中的产品网站";iconName:"link";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.openProductWebsite()}
                                            }
                                            GlassButton {
                                                visible:inspector.canRemoveStore;text:"打开 Windows 设置";iconName:"settings";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.openStoreSettings()}
                                            }
                                            GlassButton {
                                                text:"按名称搜索";iconName:"search";alignLeft:true;quiet:true
                                                width:206;implicitHeight:35;onClicked:{moreAppMenu.close();backend.searchProduct()}
                                            }
                                        }
                                    }
                                }
                            }
                            GlassButton {
                                objectName:"reviewAppPermissions";visible:inspector.canRemoveStore
                                Layout.bottomMargin:6
                                text:"权限与后台";iconName:"eye";implicitHeight:37;Layout.fillWidth:true
                                enabled:!backend.busy&&!backend.uninstallQueue.running
                                onClicked:backend.reviewAppPermissions()
                                DarkTip {visible:parent.hovered;text:win.uiText("核对当前账户的软件包声明并定位此应用。")}
                            }
                            GlassButton {
                                objectName:"uninstallAction"
                                text:inspector.storeApp?(inspector.canRemoveStore?"卸载商店应用":"打开 Windows 设置")
                                     :backend.selected.readOnly?"受保护项目（只读）":"卸载软件"
                                iconName:inspector.storeApp&&!inspector.canRemoveStore?"settings":"trash"
                                primary:true;implicitHeight:44;Layout.fillWidth:true
                                enabled:!backend.busy&&!backend.uninstallQueue.running&&(inspector.storeApp||!!backend.selected.command&&!backend.selected.readOnly)
                                onClicked:backend.uninstall()
                            }
                            SmallText {visible:!inspector.dense&&!inspector.storeApp;text:appearance.localized("将启动软件自带的卸载程序", appearance.language);font.pixelSize:Math.round(11 * appearance.fontScale);horizontalAlignment:Text.AlignHCenter;Layout.fillWidth:true;Layout.topMargin:10}
                        }
                    }
                    }
                }
                Loader {
                    objectName:"residualPageLoader";anchors.fill:parent
                    property bool visited:false
                    visible:backend.page===1||backend.page===7;active:visited
                    onVisibleChanged:if(visible)visited=true
                    Component.onCompleted:if(visible)visited=true
                    sourceComponent:ColumnLayout {
                        spacing:12
                        TitleText {text:win.uiText(win.workspaceTitle)}
                        GlassTabBar {
                            id: residualNavigation
                            objectName:"residualTabs"
                            readonly property bool compact: width < 690 * appearance.fontScale
                            Layout.fillWidth:true;spacing:6;visible:backend.page===1
                            GlassButton {objectName:"relatedResidualTab";text:"按软件";iconName:residualNavigation.compact?"":"apps";selected:!backend.maintenanceView;quiet:true;selectionRail:true;enabled:!backend.busy;onClicked:backend.showMaintenance(false)}
                            GlassButton {objectName:"maintenanceKeywordSearch";text:residualNavigation.compact?"查找":"关键词查找";iconName:residualNavigation.compact?"":"search";selected:backend.maintenanceView&&backend.maintenanceMode===5;quiet:true;selectionRail:true;enabled:!backend.busy;onClicked:backend.openMaintenance(5)}
                            GlassButton {objectName:"maintenanceTab";text:"历史残留";iconName:residualNavigation.compact?"":"clock";selected:backend.maintenanceView&&backend.maintenanceMode===0;quiet:true;selectionRail:true;enabled:!backend.busy;onClicked:backend.openMaintenance(0)}
                            GlassButton {objectName:"registryReferencesTab";text:"失效登记";iconName:residualNavigation.compact?"":"file";selected:backend.maintenanceView&&backend.maintenanceMode===6;quiet:true;selectionRail:true;enabled:!backend.busy;onClicked:backend.openMaintenance(6)}
                            Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                            GlassButton {
                                objectName:"maintenanceChooseDirectory";text:"指定目录…";iconName:residualNavigation.compact?"":"folder";quiet:true
                                visible:!backend.maintenanceView||backend.maintenanceMode===0
                                enabled:!backend.busy;onClicked:backend.chooseResidualDirectory()
                            }
                        }
                        GlassTabBar {
                            id: toolsNav
                            objectName:"windowsToolTabs"
                            readonly property bool compact: width < 835 * appearance.fontScale
                            Layout.fillWidth:true;spacing:6;visible:backend.page===7
                            component ToolTab: GlassButton {
                                property string glyph
                                iconName:toolsNav.compact?"":glyph
                                sideInset:toolsNav.compact?7:13
                                quiet:true;selectionRail:true;enabled:!backend.busy
                            }
                            ToolTab {objectName:"windowsToolsTab";text:"Windows 工具";glyph:"apps";selected:backend.maintenanceMode===4;onClicked:backend.openMaintenance(4)}
                            ToolTab {objectName:"systemReviewTab";text:"系统检查";glyph:"search";selected:backend.maintenanceMode===8;onClicked:backend.openMaintenance(8)}
                            ToolTab {objectName:"shellToolsTab";text:"桌面集成";glyph:"layers";selected:[1,2,7].includes(backend.maintenanceMode);onClicked:backend.openMaintenance([1,2,7].includes(backend.maintenanceMode)?backend.maintenanceMode:1)}
                            ToolTab {objectName:"driverToolsTab";text:"驱动包";glyph:"chip";selected:backend.maintenanceMode===3;onClicked:backend.openMaintenance(3)}
                            ToolTab {objectName:"configurationTab";text:"配置诊断";glyph:"settings";selected:backend.maintenanceMode===9;onClicked:backend.configuration.open(backend.configuration.current)}
                            Item {Layout.fillWidth:true}
                        }
                        Loader {
                            active:![8,9].includes(backend.maintenanceMode) && (backend.page===7 || ((backend.page===1 || backend.page===3) && backend.maintenanceView))
                            visible:active && backend.page!==3
                            Layout.fillWidth:true;Layout.fillHeight:true
                            sourceComponent:MaintenancePage {}
                        }
                        Loader {
                            active:backend.page===7 && backend.maintenanceMode===8
                            visible:active
                            Layout.fillWidth:true;Layout.fillHeight:true
                            sourceComponent:SystemReviewPage {}
                        }
                        Loader {
                            active:backend.page===7 && backend.maintenanceMode===9
                            visible:active
                            Layout.fillWidth:true;Layout.fillHeight:true
                            sourceComponent:ConfigurationTools {}
                        }
                        Loader {
                            // Preserve the current category and evidence while adjusting settings.
                            active:!backend.maintenanceView && (backend.page===1 || (backend.page===3 && !!backend.cleanupName))
                            visible:backend.page===1 && active && !backend.advancedPage
                            Layout.fillWidth:true;Layout.fillHeight:true
                            sourceComponent:ResidualPage {}
                        }
                        Loader {
                            active:backend.advancedPage && backend.page===1
                            visible:active
                            Layout.fillWidth:true;Layout.fillHeight:true
                            sourceComponent:AdvancedEvidencePage {}
                        }
                    }
                }
                Loader {
                    id:startupLoader; objectName:"startupPageLoader";anchors.fill:parent
                    property bool visited:false
                    visible:backend.page===2;active:visited
                    onVisibleChanged:if(visible)visited=true
                    Component.onCompleted:if(visible)visited=true
                    sourceComponent:StartupPage {}
                }
                Loader {
                    id:settingsLoader
                    objectName:"settingsPageLoader"
                    anchors.fill:parent
                    property bool visited:false
                    active:visited
                    visible:backend.page===3
                    Component.onCompleted:if(visible)visited=true
                    onVisibleChanged:if(visible)visited=true
                    sourceComponent:SettingsPage {
                        onReportRequested: reportDialog.open()
                        section:win.settingsSection
                        onSectionRequested:section => win.settingsSection=section
                        onRecoveryRequested:win.openRecords(true,false)
                    }
                }
                Loader {
                    anchors.fill:parent
                    active:backend.page===4
                    sourceComponent:ColumnLayout {
                        spacing:12
                        RowLayout {
                            Layout.fillWidth:true
                            TitleText {
                                text:win.uiText(backend.spaceSection===11?"扫描报告":backend.spaceSection===12?"磁盘活动":"空间管理")
                                Layout.fillWidth:true
                            }
                            GlassButton {
                                objectName:"spaceActivityAction"
                                visible:backend.spaceSection<11
                                text:"磁盘活动";iconName:"pulse";quiet:true;implicitHeight:34;sideInset:9
                                enabled:!backend.busy && !backend.uninstallQueue.running
                                onClicked:backend.setSpaceSection(12)
                            }
                            GlassButton {
                                objectName: "spaceReportAction"
                                text: backend.spaceSection>=11 ? "返回空间管理" : "扫描报告"
                                iconName: backend.spaceSection>=11 ? "previous" : "clock"
                                quiet:true; implicitHeight:34; sideInset:10
                                enabled: !backend.busy && !backend.uninstallQueue.running
                                onClicked: backend.showScanPlan(backend.spaceSection<11)
                            }
                            GlassButton {
                                objectName:"windowsStorageAction"
                                visible:backend.spaceSection===0
                                text:win.width<1010*appearance.fontScale ? "" : "Windows 存储设置"
                                Accessible.name:win.uiText("Windows 存储设置")
                                DarkTip {visible:parent.hovered && !parent.text;text:parent.Accessible.name}
                                iconName:"external";quiet:true;implicitHeight:34
                                enabled:!backend.busy;onClicked:backend.openSystemTool(1)
                            }
                        }
                        GlassTabBar {
                            id:storageTabs
                            objectName:"spaceTabs"
                            visible:backend.spaceSection<11
                            readonly property bool compact: width < 835 * appearance.fontScale
                            Layout.fillWidth:true
                            GlassButton {objectName:"diskUsageTab";text:"磁盘占用";sideInset:storageTabs.compact?9:14;iconName:storageTabs.compact?"":"disk";quiet:true;selectionRail:true;selected:backend.spaceSection===0;enabled:!backend.busy;onClicked:backend.setSpaceSection(0)}
                            GlassButton {id:cacheMainTab;objectName:"cacheTab";text:"缓存与临时文件";sideInset:storageTabs.compact?9:14;iconName:storageTabs.compact?"":"layers";quiet:true;selectionRail:true;selected:[1,2,4,5,8,9].includes(backend.spaceSection);enabled:!backend.busy;onClicked:backend.setSpaceSection(1)}
                            GlassButton {objectName:"fileOrganizerTab";text:"文件整理";sideInset:storageTabs.compact?9:14;iconName:storageTabs.compact?"":"folder";quiet:true;selectionRail:true;selected:backend.spaceSection===6||backend.spaceSection===7;enabled:!backend.busy;onClicked:backend.setSpaceSection(6)}
                            GlassButton {objectName:"modelStorageTab";text:"AI 模型";sideInset:storageTabs.compact?9:14;iconName:storageTabs.compact?"":"chip";quiet:true;selectionRail:true;selected:backend.spaceSection===3;enabled:!backend.busy;onClicked:backend.setSpaceSection(3)}
                            GlassButton {objectName:"privacyTab";text:"隐私审阅";sideInset:storageTabs.compact?9:14;iconName:storageTabs.compact?"":"eye";quiet:true;selectionRail:true;selected:backend.spaceSection===10;enabled:!backend.busy;onClicked:backend.setSpaceSection(10)}
                            Item {Layout.fillWidth:true}
                        }
                        Item {
                            id: cacheTabs
                            objectName:"cacheTabs"
                            readonly property bool compact: width < 960 * appearance.fontScale
                            readonly property bool splitRows: cacheFlow.children.reduce(
                                (size,tab) => size + tab.implicitWidth + cacheFlow.spacing, -cacheFlow.spacing) > cacheFlow.width
                            visible:cacheMainTab.selected
                            Layout.fillWidth:true;implicitHeight:cacheFlow.implicitHeight
                            SelectionRail {
                                objectName:"cacheTabsSelection";track:cacheFlow
                                selectedItem:cacheFlow.children.find(child=>child.selected&&child.visible)||null
                            }
                            component CacheTab: GlassButton {
                                required property int sectionId
                                required property string glyph
                                iconName: cacheTabs.compact ? "" : glyph
                                sideInset: cacheTabs.compact ? 9 : 12
                                width: cacheTabs.splitRows ? Math.floor((cacheFlow.width-2*cacheFlow.spacing)/3) : implicitWidth
                                selected: backend.spaceSection === sectionId
                                quiet: true
                                selectionRail: true
                                implicitHeight: 34
                                enabled: !backend.busy
                                onClicked: backend.setSpaceSection(sectionId)
                            }
                            Flow {
                                id:cacheFlow; x:10; width:Math.max(0,parent.width-10);spacing:11
                                CacheTab {objectName:"appCacheTab";text:"应用缓存";glyph:"apps";sectionId:1}
                                CacheTab {objectName:"tempCacheTab";text:"临时文件";glyph:"file";sectionId:2}
                                CacheTab {objectName:"managedStorageTab";text:"系统存储";glyph:"disk";sectionId:9}
                                CacheTab {objectName:"installerReviewTab";text:"遗留安装包";glyph:"file";sectionId:5}
                                CacheTab {objectName:"downloadReviewTab";text:"下载文件";glyph:"download";sectionId:8}
                                CacheTab {objectName:"desktopCleanupTab";text:"回收站与剪贴板";glyph:"folder";sectionId:4}
                            }
                        }
                        GlassTabBar {
                            objectName:"fileReviewTabs"
                            visible:backend.spaceSection===6||backend.spaceSection===7
                            Layout.fillWidth:true
                            GlassButton {objectName:"shortcutFolderTab";text:"快捷方式和空目录";selected:backend.spaceSection===6;quiet:true;selectionRail:true;implicitHeight:34;enabled:!backend.busy;onClicked:backend.setSpaceSection(6)}
                            GlassButton {objectName:"duplicateFilesTab";text:appearance.localized("重复文件", appearance.language);selected:backend.spaceSection===7;quiet:true;selectionRail:true;implicitHeight:34;enabled:!backend.busy;onClicked:backend.setSpaceSection(7)}
                            Item {Layout.fillWidth:true}
                        }
                        Loader {
                            Layout.fillWidth:true
                            Layout.fillHeight:true
                            sourceComponent:backend.spaceSection===0?diskSection:backend.spaceSection===4?desktopCleanupSection:
                                backend.spaceSection===9?managedStorageSection:backend.spaceSection===10?privacySection:
                                backend.spaceSection===11?scanPlanSection:backend.spaceSection===12?activitySection:cacheSection
                        }
                        Component {id:managedStorageSection;WindowsStoragePane {}}
                        Component {id:privacySection;PrivacyReviewPane {}}
                        Component {id:scanPlanSection;ScanPlanPane { onSettingsRequested: win.openSettings("reminders") }}
                        Component {id:activitySection;FolderActivityPage { onExclusionsRequested: win.openSettings("scan") }}
                        Component {id:diskSection;SpaceAnalysisPage {analysis:backend.space}}
                        Component {
                            id: cacheSection
                            CacheReviewPage {
                                onFamilyRequested: (index, path) => familyDialog.present(index, path)
                            }
                        }
                        Component {id:desktopCleanupSection;DesktopCleanupPage {}}
                    }
                }
                Loader {
                    id:sourcesLoader
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12;active:backend.page===9
                    sourceComponent:SoftwareSources {}
                }
                Loader {
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12;active:backend.page===8
                    sourceComponent:backend.trackingLogs.visible?libraryComponent:trackingComponent
                    Component {id:trackingComponent; InstallTrackingPage {}}
                    Component {id:libraryComponent; TrackingLogsPage {}}
                }
                Loader {
                    id:historyLoader
                    anchors.fill: parent
                    active: backend.page === 5 && !backend.lockPage
                    sourceComponent: HistoryPage {}
                    onLoaded:Qt.callLater(function(){
                        if(win.recoveryRequested && historyLoader.item){
                            win.recoveryRequested=false
                            historyLoader.item.switchView(true)
                        }
                    })
                }
                Loader { anchors.fill: parent; active: backend.lockPage; sourceComponent: LockReviewPage {} }
                Loader {
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12;active:backend.page===6&&!backend.msiPage
                    sourceComponent:RescueDrop {
                        onGuidesRequested:selectedApp=>vendorDialog.present(selectedApp ? "rescue" : "all")
                        blocked:confirmDialog.visible || informationDialog.visible || errorDialog.visible ||
                                updateDialog.visible || assistantDialog.visible || featureDialog.visible || closeGuard.visible || vendorDialog.visible||backend.sources.packages.active||backend.entryReview.active
                    }
                }
                Loader {
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12;active:backend.msiPage
                    sourceComponent:MsiPage {}
                }
                Loader {
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12
                    active:backend.queuePage&&!backend.batchResidualPage
                    sourceComponent:UninstallQueuePage {}
                }
                Loader {
                    anchors.fill:parent;anchors.topMargin:softwareHeader.implicitHeight+12
                    active:backend.batchResidualPage
                    sourceComponent:BatchResidualPage {}
                }
            }
        }
        RowLayout {
            x:workspace.x;width:workspace.width;anchors.bottom:parent.bottom;anchors.bottomMargin:5
            height:26;spacing:12;visible:backend.page!==3||backend.busy
            SmallText {
                id:operationStatus
                objectName:"operationStatus";Layout.fillWidth:true;Layout.minimumWidth:0
                maximumLineCount:1
                readonly property bool activityMode: backend.page===4 && backend.spaceSection===12
                readonly property var activityState: activityMode ? backend.folderActivity.state : null
                text:activityState && (!backend.busy || activityState.working)
                    ? win.uiText(backend.scanStopping?"正在停止…":activityState.message&&!activityState.owners.length
                        ? activityState.message : "磁盘活动 · 只观察明确选择的目录")
                    : historyLoader.item && historyLoader.item.filesOpen && !backend.busy
                    ? win.uiText("备份文件 · 按 F5 重新查找") : appearance.localizedStatus(backend.status, appearance.language)
                elide:Text.ElideRight;font.pixelSize:Math.round(11 * appearance.fontScale)
                color:activityState?.problem ? appearance.palette.warning : backend.scanActive?win.ink:win.muted
                HoverHandler {id:operationStatusHover}
                DarkTip {visible:operationStatusHover.hovered&&operationStatus.truncated;text:operationStatus.text}
            }
            GlassButton {
                objectName:"cancelNativeScan";visible:backend.scanActive && !operationStatus.activityState?.observing
                text:backend.scanStopping?"正在停止…":backend.registryBackupActive?"停止备份":"取消扫描";quiet:true;implicitHeight:26
                enabled:!backend.scanStopping;onClicked:backend.cancelScan()
            }
        }
        ProgressBar {x:win.sideWidth;y:2;width:parent.width-x;height:2;visible:backend.busy&&!backend.scanActive;indeterminate:visible;background:Rectangle {color:"transparent"}}
        }
        Rectangle {
            objectName:"windowOutline";anchors.fill:parent;radius:shell.radius
            color:"transparent";border.width:1;border.color:Qt.alpha(appearance.palette.overlay, 0.259);antialiasing:true
        }
    }
    Item {
        id:windowMask;width:shell.width;height:shell.height;visible:false;layer.enabled:shell.masked
        Rectangle {x:2;y:2;width:parent.width-4;height:parent.height-4;radius:Math.max(0,shell.radius-2);color:"white";antialiasing:true}
    }
    Repeater {
        model:[{edge:Qt.LeftEdge,x:0,y:6,w:5,h:win.height-12,cursor:Qt.SizeHorCursor},{edge:Qt.RightEdge,x:win.width-5,y:6,w:5,h:win.height-12,cursor:Qt.SizeHorCursor},{edge:Qt.TopEdge,x:6,y:0,w:win.width-12,h:5,cursor:Qt.SizeVerCursor},{edge:Qt.BottomEdge,x:6,y:win.height-5,w:win.width-12,h:5,cursor:Qt.SizeVerCursor},{edge:Qt.TopEdge|Qt.LeftEdge,x:0,y:0,w:6,h:6,cursor:Qt.SizeFDiagCursor},{edge:Qt.TopEdge|Qt.RightEdge,x:win.width-6,y:0,w:6,h:6,cursor:Qt.SizeBDiagCursor},{edge:Qt.BottomEdge|Qt.LeftEdge,x:0,y:win.height-6,w:6,h:6,cursor:Qt.SizeBDiagCursor},{edge:Qt.BottomEdge|Qt.RightEdge,x:win.width-6,y:win.height-6,w:6,h:6,cursor:Qt.SizeFDiagCursor}]
        delegate:MouseArea {required property var modelData;x:modelData.x;y:modelData.y;width:modelData.w;height:modelData.h;cursorShape:modelData.cursor;enabled:win.visibility!==Window.Maximized;onPressed:win.startSystemResize(modelData.edge)}
    }
    Loader {
        id:filePickerLoader
        property bool visited:false
        active:visited
        sourceComponent:FilePickerDialog {picker:backend.picker}
        Connections {target:backend.picker;function onRequested(){filePickerLoader.visited=true}}
    }
    GlassDialog {
        id:closeGuard; objectName:"closeGuard"
        readonly property bool tracking:backend.tracking.active&&backend.closingAction===win.uiText("安装跟踪")
        modal:true; focus:true; anchors.centerIn:parent
        closePolicy:Popup.CloseOnEscape
        width:Math.min(464,win.width-48); padding:24
        contentItem:ColumnLayout {
            spacing:14
            RowLayout {
                spacing:10; Layout.fillWidth:true
                LineIcon {name:"clock";ink:appearance.accentColor;Layout.preferredWidth:22;Layout.preferredHeight:22}
                TitleText {
                    text:win.uiText(closeGuard.tracking?"跟踪尚未结束":"正在等待操作结果")
                    font.pixelSize:Math.round(18*appearance.fontScale)
                    Layout.fillWidth:true;wrapMode:Text.Wrap
                }
            }
            SmallText {
                objectName:"closeGuardTarget"
                text:backend.closingAction;color:win.ink;font.weight:Font.DemiBold
                Layout.fillWidth:true; Layout.minimumWidth:0; wrapMode:Text.WrapAnywhere
                maximumLineCount:2;elide:Text.ElideRight
            }
            SmallText {
                text:win.uiText(closeGuard.tracking?"请返回安装跟踪，比较并保存变化，或放弃本次跟踪。":"请在操作结束后再关闭窗口。最小化不会中断当前操作。")
                Layout.fillWidth:true;wrapMode:Text.Wrap
            }
            RowLayout {
                Layout.fillWidth:true;Layout.topMargin:6;spacing:8
                Item {Layout.fillWidth:true}
                GlassButton {objectName:"closeGuardStay"; text:closeGuard.tracking?"返回跟踪":"继续等待";quiet:true
                    onClicked:{if(closeGuard.tracking)backend.navigate(8);closeGuard.close()}}
                GlassButton {
                    objectName:"closeGuardMinimize"; text:"最小化"; iconName:"minimize"; primary:true
                    onClicked:{closeGuard.close();win.showMinimized()}
                }
            }
        }
        Connections {
            target:backend
            function onChanged(){if(closeGuard.visible && !backend.closingAction)closeGuard.close()}
        }
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    GlassDialog {
        id:confirmDialog;objectName:"confirmationDialog";property string message:"";property bool backupChosen:false
        readonly property bool config:!!backend.configReview.changes
        modal:true;anchors.centerIn:parent;width:Math.min(config||backend.confirmExplorerMenu?760:630,win.width-80)
        readonly property real preferredMinimum:backend.confirmMsiOperation?319:backend.confirmStoreUninstall?285:380
        height:Math.min(win.height-80, config?630:Math.max(preferredMinimum, implicitHeaderHeight+confirmBody.implicitHeight
                        +implicitFooterHeight+2*padding+2*spacing))
        padding:25;closePolicy:Popup.CloseOnEscape
        header:Column {
            padding:25;bottomPadding:10;spacing:5
            TitleText {
                id:confirmTitle;objectName:"confirmationTitle";width:parent.width-50;text:confirmDialog.title
                font.pixelSize:Math.round(18 * appearance.fontScale);wrapMode:Text.Wrap
                maximumLineCount:4;elide:Text.ElideRight
            }
            SmallText {
                objectName:"confirmationAccount";width:parent.width-50
                text:win.uiText("操作账户")+"  ·  "+backend.accountLabel;elide:Text.ElideMiddle
                HoverHandler {id:confirmationAccountHover}
                DarkTip {visible:confirmationAccountHover.hovered&&parent.truncated;text:backend.accountLabel}
            }
        }
        contentItem:Item {
            ScrollView {
                id:confirmScroll;objectName:"confirmationScroll";anchors.fill:parent;visible:!confirmDialog.config
                clip:true;contentWidth:availableWidth
                ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                ScrollBar.vertical:SlimBar {active:size<1;policy:ScrollBar.AsNeeded}
                TextArea {
                    id:confirmBody;objectName:"confirmationBody"
                    text:(confirmTitle.truncated?confirmDialog.title+"\n\n":"")+confirmDialog.message
                    readOnly:true;selectByMouse:true;rightPadding:16;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText
                    color:win.muted;font.pixelSize:Math.round(13 * appearance.fontScale);background:Item {}
                }
            }
            Loader {
                id:configDiff;anchors.fill:parent;active:confirmDialog.config
                sourceComponent:ConfigurationReview {}
            }
        }
        onAboutToShow:{confirmBody.cursorPosition=0;confirmScroll.contentItem.contentY=0}
        footer:Row {
            spacing:10;layoutDirection:Qt.RightToLeft;rightPadding:25;bottomPadding:22
            GlassButton {
                objectName:"confirmAccept";text:backend.confirmAcceptText;primary:!backend.confirmCanBackup
                visible:!confirmDialog.config || !!configDiff.item?.available.length
                enabled:!confirmDialog.config || (!!configDiff.item?.picked.length && !configDiff.item.hiddenCount)
                onClicked:confirmDialog.accept()
            }
            GlassButton {objectName:"confirmBackupAndRecycle";visible:backend.confirmCanBackup;text:"先备份再回收";primary:true;onClicked:{confirmDialog.backupChosen=true;confirmDialog.accept()}}
            GlassButton {objectName:"confirmCancel";text:backend.confirmCancelText;onClicked:confirmDialog.reject()}
        }
        onAccepted:if(config)backend.acceptConfig(configDiff.item.picked);else if(backupChosen)backend.acceptWithBackup();else backend.accept()
        onRejected:backend.cancel()
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Connections {target:backend;function onConfirmation(title,message){confirmDialog.backupChosen=false;confirmDialog.title=title;confirmDialog.message=message;confirmDialog.open()}}
    GlassDialog {
        id:errorDialog;objectName:"operationErrorDialog";property string message:""
        modal:true;anchors.centerIn:parent;width:Math.min(660,win.width-80);height:420;padding:24;closePolicy:Popup.CloseOnEscape
        edgeColor:appearance.palette.warning
        header:Text {text:errorDialog.title;color:win.ink;font.pixelSize:Math.round(18 * appearance.fontScale);font.weight:Font.DemiBold;padding:24;bottomPadding:12;wrapMode:Text.Wrap;textFormat:Text.PlainText}
        contentItem:ScrollView {clip:true;TextArea {text:errorDialog.message;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;color:win.muted;font.pixelSize:Math.round(13 * appearance.fontScale);background:Item {}}}
        footer:Row {
            spacing:10;layoutDirection:Qt.RightToLeft;rightPadding:24;bottomPadding:22
            GlassButton {objectName:"operationErrorClose";text:appearance.localized("知道了", appearance.language);onClicked:errorDialog.close()}
            GlassButton {text:appearance.localized("复制详情", appearance.language);onClicked:backend.copyErrorDetails()}
            GlassButton {objectName:"lockFailureAction";visible:backend.lockErrorAvailable;text:"占用与重试";iconName:"search";onClicked:{backend.openLocks("failure");errorDialog.close()}}
        }
        onClosed:backend.clearLockError()
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Connections {target:backend;function onOperationFailed(title,message){errorDialog.title=title;errorDialog.message=message;errorDialog.open()}}
    GlassDialog {
        id:informationDialog
        objectName:"informationDialog"
        property string message:""
        property bool diagnostic:false
        property bool openFolder:false
        property bool locateOwner:false
        property bool copied:false
        property bool backupSuccess:false
        modal:true;focus:true;anchors.centerIn:parent
        width:Math.min(diagnostic ? Math.max(600, informationActions.implicitWidth+22) : 440,win.width-40)
        padding:22
        background:GlassOverlay {
            radius:18
            color:informationDialog.backupSuccess?Qt.tint(appearance.palette.panel,Qt.alpha(appearance.palette.success,.08)):appearance.palette.panel
            edgeColor:informationDialog.backupSuccess?appearance.palette.success:appearance.accentColor
            FeedbackPulse { id:resultPulse; objectName:"backupResultPulse"; anchors.fill:parent; cornerRadius:18 }
        }
        header:RowLayout {
            spacing:8
            Rectangle {
                id:backupSeal
                visible:informationDialog.backupSuccess
                Layout.leftMargin:22;Layout.topMargin:22
                Layout.preferredWidth:23;Layout.preferredHeight:23
                radius:12;color:"transparent";border.color:appearance.palette.success
                property real pop:0
                scale:1+pop*appearance.motionScale
                LineIcon {name:"check";ink:appearance.palette.success;width:15;height:15;anchors.centerIn:parent}
                SequentialAnimation {
                    id:successPop
                    NumberAnimation {target:backupSeal;property:"pop";from:-.40;to:.17;duration:Math.round(208*appearance.motionScale);easing.type:Easing.OutCubic}
                    NumberAnimation {target:backupSeal;property:"pop";to:0;duration:Math.round(172*appearance.motionScale);easing.type:Easing.OutCubic}
                }
            }
            Text {
                Layout.fillWidth:true;Layout.leftMargin:informationDialog.backupSuccess?0:22
                Layout.rightMargin:22;Layout.topMargin:22
                text:informationDialog.title
                Layout.minimumWidth:0
                textFormat:Text.PlainText;wrapMode:Text.Wrap
                maximumLineCount:2;elide:Text.ElideRight
                HoverHandler {id:informationTitleHover}
                DarkTip {visible:informationTitleHover.hovered && parent.truncated;text:informationDialog.title}
                color:informationDialog.backupSuccess?appearance.palette.success:win.ink
                font.pixelSize:Math.round(17*appearance.fontScale)
            }
        }
        contentItem:ScrollView {
            contentWidth:availableWidth
            implicitHeight:informationDialog.diagnostic
                ? Math.min(win.height - 260, Math.max(200, informationText.implicitHeight))
                : informationText.implicitHeight
            TextArea {
                id:informationText
                text:informationDialog.message;color:win.muted;font.pixelSize:Math.round(13*appearance.fontScale)
                readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;background:Item {}
            }
        }
        footer:Row {
            id:informationActions
            spacing:8;layoutDirection:Qt.RightToLeft;rightPadding:22;bottomPadding:18
            GlassButton {objectName:"informationClose";text:appearance.localized("关闭", appearance.language);onClicked:informationDialog.close()}
            GlassButton {visible:informationDialog.backupSuccess;text:"查看操作记录";iconName:"clock";primary:true;onClicked:{informationDialog.close();win.openRecords(false,false)}}
            GlassButton {objectName:"copyMaintenanceDetails";visible:informationDialog.diagnostic;quiet:true;text:informationDialog.copied?"已复制":"复制诊断";onClicked:{backend.copyMaintenanceDetails();informationDialog.copied=true}}
            GlassButton {objectName:"explainDiagnostic";visible:informationDialog.diagnostic;quiet:true;text:"解释此项";onClicked:{informationDialog.close();backend.explainMaintenanceDetails()}}
            GlassButton {objectName:"openMaintenanceFolder";visible:informationDialog.openFolder;quiet:true;text:"打开目录";onClicked:backend.openMaintenanceFolder()}
            GlassButton {objectName:"locateMaintenanceOwner";visible:informationDialog.locateOwner;primary:true;text:"定位关联软件";onClicked:{informationDialog.close();backend.locateMaintenanceOwner()}}
        }
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
        onClosed:resultPulse.stop()
    }
    Connections {
        target:backend
        function onRegistryBackupSucceeded() {
            informationDialog.backupSuccess=true
            resultPulse.play()
            if(appearance.motionScale>0) successPop.restart()
        }
    }
    DiagnosticsDialog { id:reportDialog }
    VerificationDialog { id:verificationDialog }
    Connections {target:backend;function onVerificationReady(){verificationDialog.open()}}
    InventoryCliDialog { id:cliDialog }
    ModelFamilyDialog { id:familyDialog }
    UsageDialog { id:usageDialog }
    VendorGuides { id:vendorDialog }
    PackageReview { id:packageDialog }
    EntryReview { id:entryDialog }
    FeatureSearch {
        id:featureDialog
        onRouteSelected:route=>{
            if (route.settings) win.openSettings(route.settings)
            else if (route.usage) { backend.navigate(0); searchBox.clear(); backend.setCategory(backend.usageCategory) }
            else if (route.cli) backend.navigate(0)
            else if (route.guides) backend.navigate(6)
            else if (route.sources) backend.openSources(route.sources)
            else if (route.entry==="startup") backend.entryReview.show()
            else if (route.entry) backend.entryReview.showDesktop(route.entry)
            else if (route.queue) backend.openUninstallQueue()
            else if (route.msi) backend.openMsi("list")
            else if (route.locks) backend.openLocks("overview")
            else if (route.storageKind!==undefined) backend.showWindowsStorage(route.storageKind)
            else if (route.privacy) backend.showPrivacy(route.privacy,route.kind)
            else if (route.tool!==undefined) backend.locateSystemTool(route.tool)
            else if (route.check!==undefined) backend.openSystemReview(route.check)
            else if (route.configuration) backend.configuration.open(route.configuration)
            else if (route.mode!==undefined) backend.openMaintenance(route.mode)
            else if (route.page===5) win.openRecords(!!route.recovery,false)
            else if (route.origins) backend.showStartupOrigins()
            else if (route.services) backend.showServices()
            else {
                if (route.page===2) backend.setStartupBackups(!!route.backups)
                backend.navigate(route.page)
                if (route.library) backend.trackingLogs.show()
                else if (route.page===8) backend.trackingLogs.dismiss()
                if (route.related) backend.showMaintenance(false)
                if (route.section!==undefined) backend.setSpaceSection(route.section)
            }
            Qt.callLater(function() {
                if (route.report) reportDialog.open()
                else if (route.usage) usageDialog.open()
                else if (route.cli) cliDialog.open()
                else if (route.guides) vendorDialog.present("all")
                else if (route.backupFiles && historyLoader.item) backend.showBackupFiles(true)
                else if (route.protection && historyLoader.item) backend.showSystemProtection(true)
                else if (route.wallpaper && settingsLoader.item) settingsLoader.item.showWallpaper()
                else if (route.accountCheck && settingsLoader.item) settingsLoader.item.showAccountCheck()
                else if (route.page===0) searchBox.forceActiveFocus()
                else win.contentItem.forceActiveFocus(Qt.OtherFocusReason)
            })
        }
    }
    ScanExplanation { id:assistantDialog }
    Connections {
        target:backend
        function onInformation(title,message) {
            informationDialog.backupSuccess=false
            informationDialog.diagnostic=false;informationDialog.openFolder=false;informationDialog.locateOwner=false
            informationDialog.title=title;informationDialog.message=message;informationDialog.open()
        }
        function onMaintenanceDetailRequested(title,message,folder,owner) {
            informationDialog.backupSuccess=false
            informationDialog.diagnostic=true;informationDialog.openFolder=folder;informationDialog.locateOwner=owner
            informationDialog.title=title;informationDialog.message=message;informationDialog.copied=false;informationDialog.open()
        }
        function onMaintenanceOwnerSearch(name){searchBox.text=name}
    }
    Timer {
        interval:0
        running:!!backend.updates.version&&backend.updates.version!==updateDialog.shownVersion
            &&win.active&&win.visibility!==Window.Minimized&&!backend.busy
            &&!confirmDialog.visible&&!errorDialog.visible&&!backend.picker.active&&!updateDialog.visible&&!assistantDialog.visible&&!informationDialog.visible&&!featureDialog.visible&&!reportDialog.visible&&!cliDialog.visible&&!familyDialog.visible&&!verificationDialog.visible&&!serviceDetailOpen&&!usageDialog.visible&&!vendorDialog.visible&&!backend.sources.packages.active&&!backend.entryReview.active
        onTriggered:{
            updateDialog.shownVersion=backend.updates.version
            updateDialog.open()
        }
    }
    GlassDialog {
        id:updateDialog
        objectName:"availableUpdateDialog"
        property string shownVersion:""
        title:appearance.localized("发现新版本", appearance.language)
        modal:true
        focus:true
        anchors.centerIn:parent
        width:Math.min(440,win.width-40)
        padding:24
        closePolicy:Popup.CloseOnEscape
        header:RowLayout {
            spacing:10
            LineIcon {
                name:"download";ink:win.accent
                Layout.preferredWidth:19;Layout.preferredHeight:19
                Layout.leftMargin:24;Layout.topMargin:22
            }
            Text {
                Layout.fillWidth:true;Layout.rightMargin:24;Layout.topMargin:22
                text:updateDialog.title;color:win.ink;font.pixelSize:Math.round(18 * appearance.fontScale);font.weight:Font.DemiBold
            }
        }
        contentItem:SmallText {
            text:appearance.localized("点击「下载最新版」打开 GitHub 发布页，即可下载单文件 EXE。", appearance.language)
            font.pixelSize:Math.round(13 * appearance.fontScale)
            wrapMode:Text.Wrap
        }
        footer:Row {
            spacing:10;layoutDirection:Qt.RightToLeft;rightPadding:24;bottomPadding:22
            GlassButton {
                objectName:"availableUpdateDownload";text:appearance.localized("下载最新版", appearance.language);primary:true
                onClicked:{updateDialog.accept();backend.updates.download()}
            }
            GlassButton {objectName:"availableUpdateLater";text:appearance.localized("稍后", appearance.language);quiet:true;onClicked:updateDialog.reject()}
        }
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Shortcut {
        sequences:[StandardKey.Find]
        enabled:!reportDialog.visible&&!cliDialog.visible&&!familyDialog.visible&&!verificationDialog.visible&&!serviceDetailOpen&&!usageDialog.visible&&!vendorDialog.visible&&!backend.sources.packages.active&&!backend.entryReview.active&&!assistantDialog.visible&&!backend.picker.active&&!confirmDialog.visible
        onActivated:{
            if (backend.page===9 && sourcesLoader.item) {
                if (!backend.sources.info.pending) sourcesLoader.item.focusSearch()
            } else {
                backend.navigate(0)
                searchBox.forceActiveFocus()
            }
        }
    }
    Shortcut {sequence:"Ctrl+K";onActivated:win.openFeatureSearch()}
    Shortcut {
        sequences:[StandardKey.Refresh]; enabled:!cliDialog.visible&&!familyDialog.visible&&!verificationDialog.visible&&!serviceDetailOpen&&!usageDialog.visible&&!vendorDialog.visible&&!backend.sources.packages.active&&!backend.entryReview.active&&!assistantDialog.visible
        onActivated:{
            if(reportDialog.visible) {
                if(!backend.picker.active) backend.diagnostics.refresh()
            } else if(backend.page===3&&win.settingsSection==="reminders") {
                if(!backend.busy && !backend.picker.active && !confirmDialog.visible) backend.scanPlan.reload()
            }
            else if(backend.page===3&&win.settingsSection==="scan")
                backend.reloadExclusions()
            else if(backend.page===3&&win.settingsSection==="integration")
                backend.readExplorerMenu(appearance.language)
            else
                backend.refresh()
        }
    }
    Shortcut {
        sequence:"Ctrl+,"
        enabled:!reportDialog.visible&&!cliDialog.visible&&!familyDialog.visible&&!verificationDialog.visible&&!serviceDetailOpen&&!usageDialog.visible&&!vendorDialog.visible&&!backend.sources.packages.active&&!backend.entryReview.active&&!assistantDialog.visible
        onActivated:{
            win.openSettings("general")
            Qt.callLater(function(){
                if(backend.page===3&&settingsLoader.item)
                    settingsLoader.item.focusCurrentCategory()
            })
        }
    }
    Component.onCompleted:{var aw=Screen.width;var ah=Screen.height;minimumWidth=Math.min(1120,Math.max(300,aw-24));minimumHeight=Math.min(700,Math.max(300,ah-24));width=Math.max(minimumWidth,Math.min(width,aw-24));height=Math.max(minimumHeight,Math.min(height,ah-24));x=Screen.virtualX+(aw-width)/2;y=Screen.virtualY+(ah-height)/2}
}
