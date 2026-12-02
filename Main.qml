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
    width:1380;height:860;minimumWidth:1120;minimumHeight:700
    visible:true;color:"transparent";title:"ClearSweep v"+backend.appVersion
    onActiveChanged:if(active&&backend&&backend.page===5)backend.refreshRecoveryStatuses()
    flags:Qt.Window|Qt.FramelessWindowHint|Qt.NoDropShadowWindowHint
    font.family:"Microsoft YaHei UI";font.pixelSize:Math.round(13 * appearance.fontScale)
    opacity:confirmDialog.visible||errorDialog.visible||updateDialog.visible||assistantDialog.visible||informationDialog.visible||backend.picker.active?1:appearance.windowOpacity
    readonly property color ink:appearance.palette.text
    readonly property color muted:appearance.palette.muted
    readonly property color accent:appearance.accentColor
    readonly property int sideWidth:width<1060?176:width<1200?205:226
    readonly property int inspectorWidth:width<1060?264:width<1200?292:322
    readonly property int motion:appearance.animationsEnabled?180:0
    palette.window:appearance.palette.background;palette.base:appearance.palette.panel;palette.text:ink;palette.windowText:ink
    palette.button:appearance.palette.panel;palette.buttonText:ink;palette.highlight:accent;palette.highlightedText:"#FFFFFF"
    component SmallText:Text {color:win.muted;font.pixelSize:Math.round(12 * appearance.fontScale);textFormat:Text.PlainText}
    component TitleText:Text {color:win.ink;font.pixelSize:Math.round(22 * appearance.fontScale);font.weight:Font.DemiBold;textFormat:Text.PlainText}
    component Rule:Rectangle {implicitHeight:1;color:"#16FFFFFF"}
    component SlimBar:ScrollBar {width:7;background:Rectangle {color:"transparent"} contentItem:Rectangle {implicitWidth:4;radius:2;color:parent.pressed?Qt.alpha(win.accent,.8):parent.hovered?"#7B7385":"#46414E"}}
    component MetaRow:RowLayout {
        property string label:"";property string value:"";spacing:10
        SmallText {text:parent.label;Layout.preferredWidth:72}
        Text {text:parent.value;color:win.ink;font.pixelSize:Math.round(12 * appearance.fontScale);textFormat:Text.PlainText;horizontalAlignment:Text.AlignRight;elide:Text.ElideMiddle;Layout.fillWidth:true;Layout.minimumWidth:0}
    }
    Rectangle {
        id:shell;anchors.fill:parent;radius:win.visibility===Window.Maximized?0:22
        color:Qt.alpha(appearance.palette.background,appearance.glassOpacity);border.width:0;clip:true
        antialiasing:true
        Item {
        id:shellContent;anchors.fill:parent
        layer.enabled:win.visibility!==Window.Maximized
        layer.effect:MultiEffect {maskEnabled:true;maskSource:windowMask;maskThresholdMin:.5;maskSpreadAtMin:.5;autoPaddingEnabled:false}
        Image {
            objectName:"desktopWallpaper"
            anchors.fill:parent;clip:true;asynchronous:true
            source:appearance.wallpaperSource
            visible:status===Image.Ready
            opacity:appearance.wallpaperStrength
            fillMode:[Image.PreserveAspectCrop,Image.PreserveAspectFit,Image.Pad][appearance.wallpaperMode]
        }
        Rectangle {
            anchors.fill:parent;visible:appearance.backdropEnabled
            gradient:Gradient {GradientStop {position:0;color:"#0AFFFFFF"} GradientStop {position:.35;color:"#01FFFFFF"} GradientStop {position:1;color:"#04000000"}}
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
                    return ![searchBox, commandActions, captionControls].some(item =>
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
        Glow {x:sideWidth-210;y:-250;width:570;height:570;opacity:.12*appearance.glowStrength;tint:"#87828E"}
        Rectangle {
            id:sidebar;x:1;y:1;width:win.sideWidth-1;height:parent.height-2;color:Qt.alpha(appearance.palette.sidebar,.65)
            Rectangle {anchors.right:parent.right;width:1;height:parent.height;color:"#1AFFFFFF"}
            Row {
                x:win.width<1060?17:25;y:27;spacing:10
                Canvas {width:31;height:35;anchors.verticalCenter:parent.verticalCenter;property color tint:win.accent;onTintChanged:requestPaint();onPaint:{var c=getContext("2d");c.reset();c.clearRect(0,0,width,height);var g=c.createLinearGradient(0,0,31,35);g.addColorStop(0,"#ECE8F4");g.addColorStop(.4,tint);g.addColorStop(1,"#A59BAE");c.strokeStyle=g;c.lineWidth=6;c.lineCap="round";c.beginPath();c.arc(16,18,12,Math.PI*.25,Math.PI*1.75);c.stroke()}}
                Column {spacing:3;Text {text:"ClearSweep";font.pixelSize:win.width<1060?16:19;font.weight:Font.DemiBold;color:win.ink} SmallText {text:appearance.localized("桌面软件管理", appearance.language);font.pixelSize:Math.round(11 * appearance.fontScale)}}
            }
            ColumnLayout {
                id:mainNav;x:17;y:win.height<760?83:111;width:parent.width-34;spacing:win.height<760?5:9
                Repeater {
                    model:[{label:"软件管理",icon:"apps",page:0},{label:"残留审阅",icon:"layers",page:1},{label:"启动管理",icon:"power",page:2},{label:"空间分析",icon:"disk",page:4}]
                    delegate:GlassButton {required property var modelData;objectName:"navPage"+modelData.page;text:modelData.label;iconName:modelData.icon;selected:backend.page===modelData.page||(backend.page>=5&&modelData.page===0);quiet:!selected;alignLeft:true;Layout.fillWidth:true;implicitHeight:win.height<760?36:45;onClicked:backend.navigate(modelData.page)}
                }
            }
            Rectangle {
                x:7;y:(win.height<760?92:125)+(backend.page>=5?0:backend.page===4?3:backend.page)*(win.height<760?41:54);width:3;height:18;radius:2;visible:backend.page!==3;color:win.accent
                Behavior on y {NumberAnimation {duration:appearance.animationsEnabled?280:0;easing.type:Easing.OutCubic}}
                Glow {anchors.centerIn:parent;width:40;height:40;opacity:appearance.glowStrength*.9}
            }
            Rule {x:24;y:mainNav.y+mainNav.height+12;width:parent.width-48}
            SmallText {x:25;y:mainNav.y+mainNav.height+22;text:appearance.localized("分类", appearance.language)}
            ScrollView {
                id:categoryScroll
                x:17;y:mainNav.y+mainNav.height+42;width:parent.width-34;height:Math.max(0,sideFooter.y-y-8);clip:true;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                ColumnLayout {
                width:categoryScroll.availableWidth;spacing:4
                Repeater {
                    model:backend.categoryItems
                    delegate:Item {
                        id:categoryItem
                        required property var modelData;objectName:"categoryTab"+modelData.category;Layout.fillWidth:true;implicitHeight:win.height<760?31:37
                        Rectangle {anchors.fill:parent;radius:11;color:backend.page===0&&backend.category===categoryItem.modelData.category?"#1AFFFFFF":categoryHover.hovered?"#0DFFFFFF":"transparent";Behavior on color {ColorAnimation {duration:win.motion}}}
                        RowLayout {
                            anchors.fill:parent;anchors.leftMargin:12;anchors.rightMargin:10;spacing:10
                            LineIcon {name:categoryItem.modelData.icon;width:17;height:17;ink:backend.page===0&&backend.category===categoryItem.modelData.category?win.ink:win.muted}
                            Text {text:categoryItem.modelData.label;color:backend.page===0&&backend.category===categoryItem.modelData.category?win.ink:win.muted;font.pixelSize:Math.round(12 * appearance.fontScale);Layout.fillWidth:true;Layout.minimumWidth:0;elide:Text.ElideRight}
                            SmallText {text:categoryItem.modelData.count<0?"—":categoryItem.modelData.count}
                        }
                        HoverHandler {id:categoryHover;cursorShape:Qt.PointingHandCursor}
                        TapHandler {enabled:!backend.busy;onTapped:{win.contentItem.forceActiveFocus(Qt.MouseFocusReason);backend.navigate(0);backend.setCategory(categoryItem.modelData.category)}}
                    }
                }
                }
            }
            ColumnLayout {
                id:sideFooter
                anchors.left:parent.left;anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:18;spacing:9
                GlassButton {objectName:"navPage3";text:appearance.localized("外观设置", appearance.language);iconName:"settings";alignLeft:true;quiet:backend.page!==3;selected:backend.page===3;Layout.fillWidth:true;onClicked:backend.navigate(3)}
                RowLayout {Layout.fillWidth:true;SmallText {text:appearance.localized("动态效果", appearance.language);Layout.fillWidth:true;Layout.leftMargin:5} GlassSwitch {objectName:"quickMotionSwitch";Layout.rightMargin:5;checked:appearance.animationsEnabled;onToggled:appearance.setOption("animationsEnabled",checked)}}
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
                        SmallText {
                            objectName:"appVersionLabel"
                            Layout.alignment:Qt.AlignVCenter
                            text:"v"+backend.appVersion
                            font.pixelSize:Math.round(12 * appearance.fontScale)
                            font.weight:Font.Medium
                        }
                        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                        AbstractButton {
                            id:updateLink
                            objectName:"updateAction"
                            Layout.alignment:Qt.AlignVCenter
                            readonly property color linkInk:!enabled?win.muted:backend.updates.version
                                ||hovered||visualFocus?win.accent:win.ink
                            text:backend.updates.checking?"检查中…":backend.updates.version?"下载更新":"检查更新"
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
                                text:backend.updates.status||(backend.updates.version?"打开 GitHub 发布页":"检查 GitHub 最新版本")
                            }
                        }
                    }
                    SmallText {
                        objectName:"updateFeedback"
                        visible:text!==""
                        text:backend.updates.status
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
                    }
                }
            }
        }
        Item {
            id:workspace;x:win.sideWidth+25;y:14;width:parent.width-x-24;height:parent.height-y-36
            RowLayout {
                id:commandbar;x:0;y:0;width:parent.width-118;height:51;spacing:15
                SmallText {visible:win.width>=1100||backend.page!==0;text:appearance.localized("工作空间  /  ", appearance.language)+["软件管理","残留审阅","启动管理","外观设置","空间分析","卸载历史","卸载救援"][backend.page];Layout.preferredWidth:170;color:"#C7BFCE"}
                Item {Layout.fillWidth:true}
                TextField {
                    id:searchBox;objectName:"appSearch";visible:backend.page===0
                    Layout.fillWidth:true;Layout.maximumWidth:430;Layout.minimumWidth:190;implicitHeight:38
                    placeholderText:appearance.localized("搜索软件名称或发布者", appearance.language);color:win.ink;placeholderTextColor:"#AAA3B4";leftPadding:38;rightPadding:56;font.pixelSize:Math.round(12 * appearance.fontScale);selectByMouse:true
                    background:Rectangle {radius:16;color:"#15FFFFFF";border.color:searchBox.activeFocus?Qt.alpha(win.accent,.75):"#32FFFFFF";Behavior on border.color {ColorAnimation {duration:win.motion}}}
                    LineIcon {x:13;anchors.verticalCenter:parent.verticalCenter;name:"search";width:17;height:17;ink:win.muted}
                    SmallText {visible:searchBox.text==="";anchors.right:parent.right;anchors.rightMargin:11;anchors.verticalCenter:parent.verticalCenter;text:"Ctrl K";font.pixelSize:Math.round(10 * appearance.fontScale)}
                    GlassButton {visible:searchBox.text!=="";anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter;width:35;height:32;iconName:"close";quiet:true;onClicked:searchBox.clear()}
                    onTextChanged:backend.search(text)
                }
                Item {Layout.fillWidth:true;Layout.maximumWidth:10}
                RowLayout {
                    id:commandActions
                    spacing:commandbar.spacing
                    GlassButton {objectName:"exportAction";visible:backend.page===0;iconName:"export";quiet:true;implicitWidth:37;enabled:!backend.busy;onClicked:backend.export();DarkTip {visible:parent.hovered;text:appearance.localized("导出当前筛选清单", appearance.language)}}
                    GlassButton {objectName:"exportHtmlAction";visible:backend.page===0;iconName:"file";quiet:true;implicitWidth:37;enabled:!backend.busy;onClicked:backend.exportAppsHtml();DarkTip {visible:parent.hovered;text:"导出应用清单 HTML"}}
                    GlassButton {objectName:"rescueAction";visible:backend.page===0;iconName:"search";text:win.width>=1250?"卸载救援":"";quiet:true;onClicked:backend.navigate(6);DarkTip {visible:parent.hovered;text:"卸载救援 · 按路径定位软件"}}
                    GlassButton {objectName:"historyAction";visible:backend.page===0;iconName:"clock";text:win.width>=1250?"卸载历史":"";quiet:true;onClicked:backend.navigate(5);DarkTip {visible:parent.hovered;text:"卸载历史与恢复中心"}}
                    GlassButton {objectName:"historyBackAction";visible:backend.page>=5;text:"返回软件管理";iconName:"apps";quiet:true;onClicked:backend.navigate(0)}
                    GlassButton {objectName:"refreshAction";visible:backend.page!==3;iconName:"refresh";quiet:true;implicitWidth:37;enabled:!backend.busy;onClicked:backend.refresh();DarkTip {visible:parent.hovered;text:appearance.localized("重新扫描 / F5", appearance.language)}}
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
                        Rectangle {anchors.fill:parent;radius:8;color:captionHover.hovered?(index===2?"#9F3E53":"#25FFFFFF"):"transparent"}
                        LineIcon {objectName:index===1?"maximizeGlyph":"captionGlyph";property string text:index===1&&win.visibility===Window.Maximized?"\uE923":"\uE922";anchors.centerIn:parent;width:14;height:14;name:index===1&&win.visibility===Window.Maximized?"restore":modelData;ink:win.ink}
                        HoverHandler {id:captionHover}
                        TapHandler {onTapped:index===0?win.showMinimized():index===1?(win.visibility===Window.Maximized?win.showNormal():win.showMaximized()):win.close()}
                        DarkTip {visible:captionHover.hovered;text:index===0?"最小化":index===1?"最大化 / 还原":"关闭"}
                    }
                }
            }
            Item {
                id:content;x:0;y:84;width:parent.width;height:parent.height-84
                property int currentPage:backend.page
                onCurrentPageChanged:if(appearance.animationsEnabled)pageEnter.restart()
                SequentialAnimation {id:pageEnter;PropertyAction {target:content;property:"opacity";value:.35} NumberAnimation {target:content;property:"opacity";to:1;duration:180;easing.type:Easing.OutCubic}}
                RowLayout {
                    anchors.fill:parent;spacing:18;visible:backend.page===0
                    ColumnLayout {
                        Layout.fillWidth:true;Layout.fillHeight:true;spacing:0
                        RowLayout {
                            Layout.fillWidth:true;Layout.bottomMargin:16;spacing:10
                            TitleText {text:backend.categoryLabel}
                            Rectangle {implicitWidth:countText.implicitWidth+18;height:23;radius:12;color:"#20FFFFFF";SmallText {id:countText;anchors.centerIn:parent;text:backend.categoryCount+" 项";font.pixelSize:Math.round(11 * appearance.fontScale)}}
                            SmallText {text:backend.totalSize+" 估算占用";elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0}
                            ComboBox {
                                id:sorter;objectName:"appSort";implicitWidth:128;implicitHeight:33;currentIndex:backend.sortMode
                                model:["名称 A—Z","体积由大到小","按发布者","日期由新到旧"]
                                background:Rectangle {radius:13;color:"#12FFFFFF";border.color:"#27FFFFFF"}
                                contentItem:SmallText {text:sorter.displayText;color:win.ink;verticalAlignment:Text.AlignVCenter;leftPadding:12;rightPadding:22}
                                indicator:LineIcon {name:"chevron";width:12;height:12;x:sorter.width-20;anchors.verticalCenter:parent.verticalCenter;ink:win.muted}
                                popup:Popup {
                                    y:sorter.height+5;width:sorter.width;implicitHeight:contentItem.implicitHeight+12;padding:6
                                    background:Rectangle {radius:12;color:appearance.palette.panel;border.color:"#42FFFFFF"}
                                    contentItem:Column {Repeater {model:sorter.model;delegate:ItemDelegate {required property string modelData;required property int index;width:sorter.width-12;height:35;text:modelData;contentItem:SmallText {text:parent.text;color:win.ink;verticalAlignment:Text.AlignVCenter} background:Rectangle {radius:7;color:parent.hovered?Qt.alpha(win.accent,.2):"transparent"} onClicked:{backend.sort(index);sorter.popup.close()}}}}
                                }
                                onActivated:backend.sort(currentIndex)
                            }
                        }
                        RowLayout {
                            Layout.fillWidth:true;Layout.leftMargin:17;Layout.rightMargin:17;Layout.bottomMargin:12;spacing:13
                            SmallText {text:appearance.localized("软件名称", appearance.language);Layout.fillWidth:true}
                            SmallText {text:appearance.localized("占用空间", appearance.language);Layout.preferredWidth:76;horizontalAlignment:Text.AlignRight}
                            SmallText {visible:win.width>=1060;text:appearance.localized("安装 / 维护日期", appearance.language);Layout.preferredWidth:107;horizontalAlignment:Text.AlignRight}
                        }
                        ListView {
                            id:appList;objectName:"applicationList";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:backend.apps
                            boundsBehavior:Flickable.StopAtBounds;reuseItems:true;spacing:2;ScrollBar.vertical:SlimBar {}
                            delegate:Item {
                                id:appRow;required property var modelData;width:ListView.view.width;height:appearance.compactRows?52:65
                                readonly property bool picked:backend.selected.id===modelData.id
                                Rectangle {anchors.fill:parent;anchors.margins:1;radius:16;color:appRow.picked?"#1DFFFFFF":rowHover.hovered?"#0BFFFFFF":"transparent";border.color:appRow.picked?Qt.alpha(win.accent,.28):"transparent";Behavior on color {ColorAnimation {duration:win.motion}}}
                                Glow {x:-58;y:-49;width:155;height:155;opacity:appRow.picked?appearance.glowStrength*.52:0;visible:appRow.picked}
                                Rectangle {x:0;y:(parent.height-height)/2;width:3;height:24;radius:2;color:win.accent;visible:appRow.picked}
                                RowLayout {
                                    anchors.fill:parent;anchors.leftMargin:17;anchors.rightMargin:17;spacing:13
                                    Image {source:appRow.modelData.iconUrl||"";Layout.preferredWidth:33;Layout.preferredHeight:33;sourceSize.width:48;sourceSize.height:48;fillMode:Image.PreserveAspectFit}
                                    ColumnLayout {
                                        Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredWidth:1;spacing:4
                                        Text {objectName:"appNameCell";text:appRow.modelData.name;color:win.ink;font.pixelSize:Math.round(14 * appearance.fontScale);textFormat:Text.PlainText;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0}
                                        SmallText {text:appRow.modelData.listSubtitle||appRow.modelData.publisher;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0;font.pixelSize:Math.round(12 * appearance.fontScale)}
                                    }
                                    Text {objectName:"appSizeCell";text:appRow.modelData.size;color:win.ink;font.pixelSize:Math.round(12 * appearance.fontScale);Layout.preferredWidth:76;horizontalAlignment:Text.AlignRight}
                                    SmallText {visible:win.width>=1060;text:appRow.modelData.dateDisplay||appRow.modelData.date;Layout.preferredWidth:107;horizontalAlignment:Text.AlignRight}
                                }
                                Rectangle {x:18;anchors.bottom:parent.bottom;width:parent.width-36;height:1;color:appRow.picked?"transparent":"#0BFFFFFF"}
                                HoverHandler {id:rowHover;cursorShape:Qt.PointingHandCursor}
                                TapHandler {onTapped:backend.select(appRow.modelData.id)}
                                DarkTip {visible:rowHover.hovered;text:appRow.modelData.listTooltip||appRow.modelData.name}
                            }
                            SmallText {visible:appList.count===0&&!backend.busy;anchors.centerIn:parent;text:appearance.localized("没有找到匹配的软件", appearance.language)}
                        }
                        Rule {Layout.fillWidth:true;Layout.topMargin:9;Layout.bottomMargin:10}
                        RowLayout {Layout.fillWidth:true;spacing:12;SmallText {text:appearance.localized("显示 ", appearance.language)+backend.visibleCount+" / "+backend.categoryCount+" 项"} SmallText {text:backend.dateHint;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0;horizontalAlignment:Text.AlignRight;font.pixelSize:Math.round(11 * appearance.fontScale)}}
                    }
                    GlassPanel {
                        id:inspector;objectName:"appInspector";readonly property bool compact:height<550
                        property bool moreActions:false
                        Layout.preferredWidth:win.inspectorWidth;Layout.fillHeight:true
                        ColumnLayout {
                            anchors.fill:parent;anchors.margins:inspector.compact?16:23;spacing:0
                            SmallText {text:appearance.localized("软件详情", appearance.language);font.pixelSize:Math.round(14 * appearance.fontScale);color:win.ink;Layout.bottomMargin:inspector.compact?16:25}
                            RowLayout {
                                Layout.fillWidth:true;spacing:13;Layout.bottomMargin:18
                                Image {source:backend.selected.iconUrl||"";Layout.preferredWidth:inspector.compact?45:57;Layout.preferredHeight:inspector.compact?45:57;sourceSize.width:72;sourceSize.height:72;fillMode:Image.PreserveAspectFit}
                                ColumnLayout {
                                    Layout.fillWidth:true;Layout.minimumWidth:0;spacing:6
                                    Text {id:identity;objectName:"detailIdentityName";text:backend.selected.name||"选择一个软件";color:win.ink;font.pixelSize:inspector.compact?18:23;font.weight:Font.DemiBold;wrapMode:Text.Wrap;maximumLineCount:2;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0;DarkTip {visible:identityHover.hovered&&identity.truncated;text:identity.text} HoverHandler {id:identityHover}}
                                    SmallText {text:(backend.selected.version||"—")+" · "+(backend.selected.publisher||"软件详情");elide:Text.ElideRight;Layout.fillWidth:true}
                                }
                            }
                            ScrollView {
                                id:detailScroll;objectName:"detailMetadataScroll";Layout.fillWidth:true;Layout.fillHeight:true;clip:true;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff;ScrollBar.vertical:SlimBar {}
                                ColumnLayout {
                                    width:detailScroll.availableWidth;spacing:inspector.compact?12:18
                                    MetaRow {label:"版本";value:backend.selected.version||"—";Layout.fillWidth:true}
                                    MetaRow {label:"估算大小";value:backend.selected.size||"—";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.measurement;label:"实测逻辑大小";value:backend.selected.measurement||"";Layout.fillWidth:true}
                                    MetaRow {label:"安装器申报日期";value:backend.selected.reportedDate||"未提供";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.registryUpdated;label:"登记更新时间";value:backend.selected.registryUpdated||"";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.firstSeen;label:backend.selected.firstCatalog?"首次入库":"首次发现";value:backend.selected.firstSeen||"";Layout.fillWidth:true}
                                    MetaRow {visible:!!backend.selected.versionChanged;label:"观察到版本变化";value:backend.selected.versionChanged||"";Layout.fillWidth:true}
                                    MetaRow {label:"登记来源";value:backend.selected.sharedUserRecord?"用户共享登记":backend.selected.view==="Registry32"?"32 位注册表":backend.selected.view==="Registry64"?"64 位注册表":backend.selected.view==="Appx"?"当前用户 Appx":"—";Layout.fillWidth:true}
                                    Rule {Layout.fillWidth:true;Layout.topMargin:8;Layout.bottomMargin:4}
                                    SmallText {text:appearance.localized("安装位置", appearance.language)}
                                    Rectangle {
                                        Layout.fillWidth:true;implicitHeight:locationText.implicitHeight+22;radius:12;color:"#0CFFFFFF";border.color:"#19FFFFFF"
                                        Text {id:locationText;x:11;y:11;width:parent.width-22;text:backend.selected.location||"软件未提供安装位置";color:win.muted;font.pixelSize:Math.round(12 * appearance.fontScale);textFormat:Text.PlainText;wrapMode:Text.WrapAnywhere;maximumLineCount:4;elide:Text.ElideMiddle}
                                        HoverHandler {id:locationHover}
                                        DarkTip {visible:locationHover.hovered&&!!backend.selected.location;text:backend.selected.location||""}
                                    }
                                    GlassButton {
                                        objectName:"measureAppAction";visible:!!backend.selected.location&&backend.selected.category!=="store"
                                        text:backend.selected.measurement?"重新计算目录大小":"计算目录大小"
                                        iconName:"disk";alignLeft:true;quiet:true;Layout.fillWidth:true;implicitHeight:35
                                        enabled:!backend.busy;onClicked:backend.measureApp()
                                    }
                                    GlassButton {
                                        objectName:"moreAppActions";visible:!!backend.selected.id
                                        text:inspector.moreActions?"收起更多操作":"更多操作"
                                        iconName:"layers";alignLeft:true;quiet:true;Layout.fillWidth:true;implicitHeight:35
                                        onClicked:inspector.moreActions=!inspector.moreActions
                                    }
                                    GlassButton {
                                        visible:inspector.moreActions&&!!backend.selected.registryLocation
                                        text:"定位注册表";iconName:"list";alignLeft:true;quiet:true
                                        Layout.fillWidth:true;implicitHeight:35;onClicked:backend.openRegistry()
                                    }
                                    GlassButton {
                                        visible:inspector.moreActions&&!!backend.selected.productWebsite
                                        text:"打开登记中的产品网站";iconName:"link";alignLeft:true;quiet:true
                                        Layout.fillWidth:true;implicitHeight:35;onClicked:backend.openProductWebsite()
                                        DarkTip {visible:parent.hovered;text:backend.selected.productWebsite||""}
                                    }
                                    GlassButton {
                                        visible:inspector.moreActions&&!!backend.selected.name
                                        text:"按名称搜索";iconName:"search";alignLeft:true;quiet:true
                                        Layout.fillWidth:true;implicitHeight:35;onClicked:backend.searchProduct()
                                    }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth:true;Layout.topMargin:16;Layout.bottomMargin:inspector.compact?17:27;spacing:7
                                Repeater {
                                    model:[{label:"打开目录",icon:"folder",action:0},{label:"审阅残留",icon:"layers",action:1},{label:"复制命令",icon:"copy",action:2}]
                                    delegate:GlassButton {
                                        required property var modelData
                                        objectName:modelData.action===0?"folderAction":modelData.action===1?"scanAction":"copyCommandAction"
                                        Layout.fillWidth:true;implicitHeight:62;implicitWidth:65;iconName:modelData.icon;text:modelData.label;stacked:true
                                        enabled:!backend.busy&&(modelData.action===0?!!backend.selected.location:modelData.action===1?!!backend.selected.id&&backend.selected.category!=="store":!!backend.selected.command)
                                        onClicked:modelData.action===0?backend.openFolder():modelData.action===1?backend.scan():backend.copyCommand()
                                        DarkTip {visible:parent.hovered;text:parent.modelData.label}
                                    }
                                }
                            }
                            GlassButton {objectName:"uninstallAction";text:backend.selected.category==="store"?"在系统中管理":backend.selected.readOnly?"受保护项目（只读）":"卸载软件";iconName:"trash";primary:true;implicitHeight:44;Layout.fillWidth:true;enabled:!backend.busy&&(backend.selected.category==="store"||!!backend.selected.command&&!backend.selected.readOnly);onClicked:backend.uninstall()}
                            SmallText {text:appearance.localized("将启动软件自带的卸载程序", appearance.language);font.pixelSize:Math.round(11 * appearance.fontScale);horizontalAlignment:Text.AlignHCenter;Layout.fillWidth:true;Layout.topMargin:10}
                        }
                    }
                }
                ColumnLayout {
                    anchors.fill:parent;visible:backend.page===1;spacing:17
                    RowLayout {
                        Layout.fillWidth:true
                        TitleText {text:appearance.localized("残留审阅", appearance.language)}
                        Item {Layout.fillWidth:true}
                        GlassButton {objectName:"relatedResidualTab";text:appearance.localized("按软件审阅", appearance.language);selected:!backend.maintenanceView;quiet:!selected;enabled:!backend.busy;onClicked:backend.showMaintenance(false)}
                        GlassButton {objectName:"maintenanceTab";text:appearance.localized("专项扫描", appearance.language);selected:backend.maintenanceView;quiet:!selected;enabled:!backend.busy;onClicked:backend.showMaintenance(true)}
                    }
                    Loader {
                        active:backend.maintenanceView
                        visible:active
                        Layout.fillWidth:true;Layout.fillHeight:true
                        sourceComponent:MaintenancePage {}
                    }
                    GlassPanel {visible:!backend.maintenanceView;Layout.fillWidth:true;implicitHeight:82;Column {anchors.left:parent.left;anchors.right:parent.right;anchors.leftMargin:21;anchors.rightMargin:21;anchors.verticalCenter:parent.verticalCenter;spacing:9;Text {text:backend.cleanupName;color:win.ink;font.pixelSize:Math.round(16 * appearance.fontScale);font.weight:Font.DemiBold;elide:Text.ElideRight;width:parent.width;textFormat:Text.PlainText} SmallText {text:backend.cleanupSummary;width:parent.width;elide:Text.ElideRight}}}
                    GlassPanel {
                        visible:!backend.maintenanceView
                        Layout.fillWidth:true;Layout.fillHeight:true
                        ListView {
                            id:residueList;objectName:"residueList";anchors.fill:parent;anchors.margins:9;clip:true;model:backend.residuals;spacing:3;ScrollBar.vertical:SlimBar {}
                            delegate:Rectangle {
                                id:residue;required property var modelData;required property int index;width:ListView.view.width;height:88;radius:12;color:resHover.hovered?"#0DFFFFFF":"transparent"
                                RowLayout {
                                    anchors.fill:parent;anchors.margins:13;spacing:12
                                    CheckBox {
                                        id:selection;objectName:"residualCheckbox";checked:residue.modelData.selected;enabled:residue.modelData.canClean&&residue.modelData.kind!=="注册表";onClicked:backend.toggleResidual(residue.index,checked)
                                        indicator:Rectangle {implicitWidth:20;implicitHeight:20;radius:6;color:selection.checked?Qt.alpha(win.accent,.4):"#19FFFFFF";border.color:selection.enabled?win.accent:"#514C5B";LineIcon {anchors.centerIn:parent;name:"check";width:13;height:13;ink:win.ink;visible:selection.checked}}
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth:true;Layout.minimumWidth:0;spacing:5
                                        Text {text:residue.modelData.path;color:win.ink;font.pixelSize:Math.round(13 * appearance.fontScale);textFormat:Text.PlainText;elide:Text.ElideMiddle;Layout.fillWidth:true;Layout.minimumWidth:0}
                                        SmallText {text:residue.modelData.evidence;elide:Text.ElideRight;Layout.fillWidth:true;Layout.minimumWidth:0}
                                        SmallText {visible:!!residue.modelData.risk;text:residue.modelData.risk||"";font.pixelSize:Math.round(11 * appearance.fontScale);color:residue.modelData.canClean?"#D9B07B":win.muted;Layout.fillWidth:true;elide:Text.ElideRight}
                                    }
                                    SmallText {text:residue.modelData.canClean?"需审阅":"仅供查看";color:residue.modelData.canClean?"#D9B07B":win.muted}
                                    SmallText {text:residue.modelData.size;Layout.preferredWidth:75;horizontalAlignment:Text.AlignRight}
                                }
                                HoverHandler {id:resHover}
                                DarkTip {visible:resHover.hovered;text:residue.modelData.path+"\n\n"+residue.modelData.evidence+"\n"+(residue.modelData.risk||"")}
                            }
                            SmallText {visible:residueList.count===0;anchors.centerIn:parent;text:backend.busy?"正在审阅目录…":backend.cleanupSummary}
                        }
                    }
                    RowLayout {visible:!backend.maintenanceView;Layout.fillWidth:true;SmallText {text:appearance.localized("已选 ", appearance.language)+backend.cleanCount+" 项 · "+backend.cleanSize} Item {Layout.fillWidth:true} GlassButton {text:appearance.localized("移除孤立登记…", appearance.language);enabled:backend.canRegistry&&!backend.busy;onClicked:backend.removeRegistry()} GlassButton {objectName:"recycleResidualAction";text:appearance.localized("移入回收站…", appearance.language);iconName:"trash";primary:true;enabled:backend.cleanCount>0&&!backend.busy;onClicked:backend.recycle()}}
                }
                ColumnLayout {
                    anchors.fill:parent;visible:backend.page===2;spacing:17
                    TitleText {text:appearance.localized("启动管理", appearance.language)}
                    SmallText {text:appearance.localized("当前用户入口可以备份禁用和恢复；系统范围仅供查看。", appearance.language)}
                    GlassPanel {
                        Layout.fillWidth:true;Layout.fillHeight:true
                        ColumnLayout {
                            anchors.fill:parent;anchors.margins:12;spacing:8
                            RowLayout {Layout.fillWidth:true;Layout.margins:10;SmallText {text:appearance.localized("启动项目", appearance.language);Layout.preferredWidth:170} SmallText {text:appearance.localized("命令或文件", appearance.language);Layout.fillWidth:true} SmallText {text:appearance.localized("范围", appearance.language);Layout.preferredWidth:100} SmallText {text:appearance.localized("状态", appearance.language);Layout.preferredWidth:86}}
                            Rule {Layout.fillWidth:true}
                            ListView {
                                id:startupList;objectName:"startupList";currentIndex:backend.startupIndex
                                onCurrentIndexChanged:if(currentIndex>=0)positionViewAtIndex(currentIndex,ListView.Contain)
                                Layout.fillWidth:true;Layout.fillHeight:true;clip:true;model:backend.startups;spacing:4;ScrollBar.vertical:SlimBar {}
                                delegate:Rectangle {
                                    id:startupRow;required property var modelData;required property int index
                                    width:ListView.view.width;height:appearance.compactRows?46:58;radius:12;color:backend.startupIndex===index?Qt.alpha(win.accent,.13):startupHover.hovered?"#0CFFFFFF":"transparent"
                                    RowLayout {anchors.fill:parent;anchors.margins:10;spacing:10;Text {text:startupRow.modelData.name;color:win.ink;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.preferredWidth:170;elide:Text.ElideRight} SmallText {text:startupRow.modelData.command;elide:Text.ElideMiddle;Layout.fillWidth:true;Layout.minimumWidth:0} SmallText {text:startupRow.modelData.scope;Layout.preferredWidth:100} SmallText {text:startupRow.modelData.state;color:startupRow.modelData.disabled?"#D9B07B":"#7BCBB2";Layout.preferredWidth:86}}
                                    HoverHandler {id:startupHover;cursorShape:Qt.PointingHandCursor}
                                    TapHandler {onTapped:backend.selectStartup(startupRow.index)}
                                    DarkTip {visible:startupHover.hovered;text:startupRow.modelData.command}
                                }
                                SmallText {visible:startupList.count===0&&!backend.busy;anchors.centerIn:parent;text:appearance.localized("没有发现启动入口", appearance.language)}
                            }
                        }
                    }
                    RowLayout {Layout.fillWidth:true;SmallText {text:backend.startups.length+" 个启动入口"} Item {Layout.fillWidth:true} SmallText {visible:!!backend.startupSelected.name&&!backend.startupSelected.manage;text:appearance.localized("系统范围入口只读", appearance.language)} GlassButton {text:backend.startupSelected.disabled?"恢复启动入口…":"备份并禁用…";primary:true;enabled:!!backend.startupSelected.manage&&!backend.busy;onClicked:backend.changeStartup()}}
                }
                ColumnLayout {
                    anchors.fill:parent;visible:backend.page===3;spacing:16
                    RowLayout {
                        Layout.fillWidth:true
                        TitleText {text:appearance.localized("外观设置", appearance.language)}
                        Item {Layout.fillWidth:true}
                        SmallText {
                            id:appearanceSaveStatus
                            objectName:"appearanceSaveStatus"
                            text:appearance.saveMessage;elide:Text.ElideRight;Layout.maximumWidth:340
                            HoverHandler {id:appearanceStatusHover}
                            DarkTip {visible:appearanceStatusHover.hovered&&appearanceSaveStatus.truncated;text:appearanceSaveStatus.text}
                        }
                    }
                    Loader {
                        id:appearanceLoader;objectName:"appearancePageLoader"
                        Layout.fillWidth:true;Layout.fillHeight:true
                        property bool visited:false
                        active:visited;source:"ui/AppearancePage.qml"
                        Component.onCompleted:if(backend.page===3)visited=true
                        Connections {target:backend;function onChanged(){if(backend.page===3)appearanceLoader.visited=true}}
                    }
                }
                Loader {
                    anchors.fill:parent
                    active:backend.page===4
                    sourceComponent:ColumnLayout {
                        spacing:14
                        RowLayout {
                            Layout.fillWidth:true
                            GlassButton {text:appearance.localized("磁盘占用", appearance.language);iconName:"disk";selected:backend.spaceSection===0;enabled:!backend.busy;onClicked:backend.setSpaceSection(0)}
                            GlassButton {objectName:"cacheTab";text:appearance.localized("应用缓存", appearance.language);iconName:"layers";selected:backend.spaceSection===1;enabled:!backend.busy;onClicked:backend.setSpaceSection(1)}
                            GlassButton {text:appearance.localized("临时文件", appearance.language);selected:backend.spaceSection===2;enabled:!backend.busy;onClicked:backend.setSpaceSection(2)}
                            GlassButton {text:appearance.localized("AI 模型", appearance.language);selected:backend.spaceSection===3;enabled:!backend.busy;onClicked:backend.setSpaceSection(3)}
                            Item {Layout.fillWidth:true}
                        }
                        Loader {
                            Layout.fillWidth:true
                            Layout.fillHeight:true
                            sourceComponent:backend.spaceSection===0?diskSection:cacheSection
                        }
                        Component {id:diskSection;SpaceAnalysisPage {analysis:backend.space}}
                        Component {id:cacheSection;CacheReviewPage {}}
                    }
                }
                Loader {
                    anchors.fill: parent
                    active: backend.page === 5
                    sourceComponent: HistoryPage {}
                }
                Loader {anchors.fill:parent;active:backend.page===6;sourceComponent:RescuePage {}}
            }
        }
        SmallText {x:win.sideWidth+25;anchors.bottom:parent.bottom;anchors.bottomMargin:10;width:parent.width-x-35;visible:backend.page!==3||backend.busy;text:backend.status;elide:Text.ElideRight;font.pixelSize:Math.round(11 * appearance.fontScale);color:"#938A9F"}
        ProgressBar {x:win.sideWidth;y:2;width:parent.width-x;height:2;visible:backend.busy;indeterminate:backend.busy;background:Rectangle {color:"transparent"}}
        }
        Rectangle {
            objectName:"windowOutline";anchors.fill:parent;radius:shell.radius
            color:"transparent";border.width:1;border.color:"#42FFFFFF";antialiasing:true
        }
    }
    Item {
        id:windowMask;width:shell.width;height:shell.height;visible:false;layer.enabled:true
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
    Dialog {
        id:confirmDialog;objectName:"confirmationDialog";property string message:"";property bool backupChosen:false
        modal:true;anchors.centerIn:parent;width:Math.min(630,win.width-80);height:430;padding:25;closePolicy:Popup.CloseOnEscape
        background:Rectangle {color:appearance.palette.panel;border.color:Qt.alpha(win.accent,.42);radius:21}
        header:Text {text:confirmDialog.title;color:win.ink;font.pixelSize:Math.round(18 * appearance.fontScale);font.weight:Font.DemiBold;padding:25;bottomPadding:12;wrapMode:Text.Wrap;textFormat:Text.PlainText}
        contentItem:ScrollView {clip:true;TextArea {text:confirmDialog.message;readOnly:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;color:win.muted;font.pixelSize:Math.round(13 * appearance.fontScale);background:Item {}}}
        footer:Row {
            spacing:10;layoutDirection:Qt.RightToLeft;rightPadding:25;bottomPadding:22
            GlassButton {objectName:"confirmAccept";text:backend.confirmAcceptText;primary:!backend.confirmCanBackup;onClicked:confirmDialog.accept()}
            GlassButton {objectName:"confirmBackupAndRecycle";visible:backend.confirmCanBackup;text:"先备份再回收";primary:true;onClicked:{confirmDialog.backupChosen=true;confirmDialog.accept()}}
            GlassButton {objectName:"confirmCancel";text:backend.confirmCancelText;onClicked:confirmDialog.reject()}
        }
        onAccepted:if(backupChosen)backend.acceptWithBackup();else backend.accept()
        onRejected:backend.cancel()
        enter:Transition {NumberAnimation {property:"opacity";from:0;to:1;duration:win.motion}}
        exit:Transition {NumberAnimation {property:"opacity";from:1;to:0;duration:win.motion}}
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Connections {target:backend;function onConfirmation(title,message){confirmDialog.backupChosen=false;confirmDialog.title=title;confirmDialog.message=message;confirmDialog.open()}}
    Dialog {
        id:errorDialog;objectName:"operationErrorDialog";property string message:""
        modal:true;anchors.centerIn:parent;width:Math.min(660,win.width-80);height:420;padding:24;closePolicy:Popup.CloseOnEscape
        background:Rectangle {color:appearance.palette.panel;border.color:"#7B8F6D57";radius:21}
        header:Text {text:errorDialog.title;color:win.ink;font.pixelSize:Math.round(18 * appearance.fontScale);font.weight:Font.DemiBold;padding:24;bottomPadding:12;wrapMode:Text.Wrap;textFormat:Text.PlainText}
        contentItem:ScrollView {clip:true;TextArea {text:errorDialog.message;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;color:win.muted;font.pixelSize:Math.round(13 * appearance.fontScale);background:Item {}}}
        footer:Row {spacing:10;layoutDirection:Qt.RightToLeft;rightPadding:24;bottomPadding:22;GlassButton {objectName:"operationErrorClose";text:appearance.localized("知道了", appearance.language);onClicked:errorDialog.close()} GlassButton {text:appearance.localized("复制详情", appearance.language);onClicked:backend.copyErrorDetails()}}
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Connections {target:backend;function onOperationFailed(title,message){errorDialog.title=title;errorDialog.message=message;errorDialog.open()}}
    Dialog {
        id:informationDialog
        objectName:"informationDialog"
        property string message:""
        property bool diagnostic:false
        property bool openFolder:false
        property bool locateOwner:false
        property bool copied:false
        modal:true;focus:true;anchors.centerIn:parent;width:Math.min(diagnostic?600:440,win.width-40);padding:22
        background:Rectangle {color:appearance.palette.panel;border.color:Qt.alpha(win.accent,.42);radius:18}
        header:Text {text:informationDialog.title;color:win.ink;font.pixelSize:Math.round(17*appearance.fontScale);padding:22;bottomPadding:0}
        contentItem:ScrollView {
            contentWidth:availableWidth
            implicitHeight:informationDialog.diagnostic?200:informationText.implicitHeight
            TextArea {
                id:informationText
                text:informationDialog.message;color:win.muted;font.pixelSize:Math.round(13*appearance.fontScale)
                readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText;background:Item {}
            }
        }
        footer:Row {
            spacing:8;layoutDirection:Qt.RightToLeft;rightPadding:22;bottomPadding:18
            GlassButton {objectName:"informationClose";text:appearance.localized("关闭", appearance.language);onClicked:informationDialog.close()}
            GlassButton {objectName:"copyMaintenanceDetails";visible:informationDialog.diagnostic;quiet:true;text:informationDialog.copied?"已复制":"复制诊断";onClicked:{backend.copyMaintenanceDetails();informationDialog.copied=true}}
            GlassButton {visible:informationDialog.diagnostic;quiet:true;text:"AI 解释";onClicked:{informationDialog.close();backend.explainMaintenanceDetails()}}
            GlassButton {objectName:"openMaintenanceFolder";visible:informationDialog.openFolder;quiet:true;text:"打开目录";onClicked:backend.openMaintenanceFolder()}
            GlassButton {objectName:"locateMaintenanceOwner";visible:informationDialog.locateOwner;primary:true;text:"定位关联软件";onClicked:{informationDialog.close();backend.locateMaintenanceOwner()}}
        }
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Dialog {
        id:assistantDialog
        property string contextText:""
        property string reply:""
        modal:true;focus:true;anchors.centerIn:parent;width:Math.min(530,win.width-40);padding:22
        background:Rectangle {color:appearance.palette.panel;border.color:Qt.alpha(win.accent,.42);radius:18}
        header:Text {text:appearance.localized("结果说明", appearance.language);color:win.ink;font.pixelSize:Math.round(18*appearance.fontScale);padding:22;bottomPadding:0}
        contentItem:ColumnLayout {
            spacing:10
            SmallText {text:assistantDialog.contextText;wrapMode:Text.Wrap;Layout.fillWidth:true}
            SmallText {text:appearance.localized("可选用本机 Ollama 解释。填写模型和问题后，只会发送上方说明及你输入的问题。", appearance.language);wrapMode:Text.Wrap;Layout.fillWidth:true}
            TextField {
                id:assistantModel
                Layout.fillWidth:true;placeholderText:appearance.localized("已安装的 Ollama 模型名称", appearance.language);maximumLength:96;selectByMouse:true
                color:win.ink;background:Rectangle {color:"#1DFFFFFF";radius:6}
            }
            TextField {
                id:assistantQuestion
                Layout.fillWidth:true;placeholderText:appearance.localized("例如：这个项目删了会有什么影响？", appearance.language);maximumLength:600;selectByMouse:true
                color:win.ink;background:Rectangle {color:"#1DFFFFFF";radius:6}
            }
            ScrollView {
                visible:!!assistantDialog.reply
                Layout.fillWidth:true;implicitHeight:140
                TextArea {text:assistantDialog.reply;readOnly:true;selectByMouse:true;textFormat:TextEdit.PlainText;wrapMode:TextEdit.Wrap;color:win.muted;background:Item {}}
            }
        }
        footer:Row {
            spacing:8;layoutDirection:Qt.RightToLeft;rightPadding:22;bottomPadding:18
            GlassButton {text:backend.busy?"等待回复…":"询问本机模型";primary:true;enabled:!backend.busy&&!!assistantModel.text.trim()&&!!assistantQuestion.text.trim();onClicked:backend.askAssistant(assistantModel.text,assistantQuestion.text)}
            GlassButton {text:appearance.localized("关闭", appearance.language);quiet:true;onClicked:assistantDialog.close()}
        }
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Connections {
        target:backend
        function onInformation(title,message) {
            informationDialog.diagnostic=false;informationDialog.openFolder=false;informationDialog.locateOwner=false
            informationDialog.title=title;informationDialog.message=message;informationDialog.open()
        }
        function onMaintenanceDetailRequested(title,message,folder,owner) {
            informationDialog.diagnostic=true;informationDialog.openFolder=folder;informationDialog.locateOwner=owner
            informationDialog.title=title;informationDialog.message=message;informationDialog.copied=false;informationDialog.open()
        }
        function onMaintenanceOwnerSearch(name){searchBox.text=name}
        function onExplanation(message){assistantDialog.contextText=message;assistantDialog.reply="";assistantQuestion.clear();assistantDialog.open()}
        function onAssistantReply(message){assistantDialog.reply=message}
    }
    Timer {
        interval:0
        running:!!backend.updates.version&&backend.updates.version!==updateDialog.shownVersion
            &&win.active&&win.visibility!==Window.Minimized&&!backend.busy
            &&!confirmDialog.visible&&!errorDialog.visible&&!backend.picker.active&&!updateDialog.visible&&!assistantDialog.visible&&!informationDialog.visible
        onTriggered:{
            updateDialog.shownVersion=backend.updates.version
            updateDialog.open()
        }
    }
    Dialog {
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
        background:Rectangle {
            color:appearance.palette.panel
            border.color:Qt.alpha(win.accent,.42)
            radius:18
        }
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
        enter:Transition {NumberAnimation {property:"opacity";from:0;to:1;duration:win.motion}}
        exit:Transition {NumberAnimation {property:"opacity";from:1;to:0;duration:win.motion}}
        Overlay.modal:Rectangle {color:"#99060609";radius:shell.radius;antialiasing:true}
    }
    Connections {target:appearance;function onChanged(){if(!appearance.animationsEnabled){pageEnter.stop();content.opacity=1}}}
    Shortcut {sequences:[StandardKey.Find];onActivated:{backend.navigate(0);searchBox.forceActiveFocus()}}
    Shortcut {sequence:"Ctrl+K";onActivated:{backend.navigate(0);searchBox.forceActiveFocus()}}
    Shortcut {sequences:[StandardKey.Refresh];onActivated:backend.refresh()}
    Shortcut {sequence:"Ctrl+,";onActivated:backend.navigate(3)}
    Component.onCompleted:{var aw=Screen.width;var ah=Screen.height;minimumWidth=Math.min(1120,Math.max(300,aw-24));minimumHeight=Math.min(700,Math.max(300,ah-24));width=Math.max(minimumWidth,Math.min(width,aw-24));height=Math.max(minimumHeight,Math.min(height,ah-24));x=Screen.virtualX+(aw-width)/2;y=Screen.virtualY+(ah-height)/2}
}
