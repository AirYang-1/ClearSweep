import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id:page
    objectName:"repairGuidePage"
    readonly property var service:backend.configuration.repairs
    readonly property var view:service.info
    readonly property var entry:view.row
    readonly property bool busy:service.loading||backend.busy
    readonly property bool compact:width<775*appearance.fontScale
    readonly property bool enabledGuide:!!entry.key&&entry.supported&&!busy
    function t(key){return appearance.localized(key||"",appearance.language)}
    function value(raw){return typeof raw==="number"?raw.toLocaleString(Qt.locale(),"f",0):t(raw)}
    function filter(group){service.filter(group,query.text)}
    Component.onCompleted:service.resume()
    spacing:9

    component Copy:Text {
        Layout.minimumWidth:0;Layout.fillWidth:true
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        font.pixelSize:Math.round(12*appearance.fontScale)
        color:appearance.palette.muted
    }
    component Heading:Copy {
        color:appearance.palette.text;font.weight:Font.DemiBold
        font.pixelSize:Math.round(13*appearance.fontScale)
    }
    component Action:GlassButton {
        implicitHeight:35;sideInset:page.compact?9:13
        enabled:!page.busy
    }
    component Group:Action {
        required property string scope
        selected:page.view.group===scope;quiet:!selected
        onClicked:page.filter(scope)
    }
    RowLayout {
        Layout.fillWidth:true;spacing:5
        Group {objectName:"repairAll";scope:"all";text:"全部"}
        Group {objectName:"repairApps";scope:"apps";text:"应用"}
        Group {objectName:"repairSystem";scope:"system";text:"系统"}
        Group {objectName:"repairNetwork";scope:"network";text:"网络"}
        Group {objectName:"repairDevice";scope:"device";text:"设备"}
        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
        Action {
            objectName:"repairReset";quiet:true
            visible:!!page.view.baseline||!!page.view.latest
            text:"清除读数"
            Accessible.name:page.t("清除读数")
            DarkTip {visible:parent.hovered;text:page.t("仅清除本次运行中这一项的对照读数。")}
            onClicked:page.service.act(page.entry.key,"reset")
        }
        Action {
            objectName:"repairCheck";primary:true;iconName:page.compact?"":"refresh"
            text:page.service.loading?"正在读取…":page.view.baseline?"重新核对":"核对现状"
            enabled:page.enabledGuide
            DarkTip {visible:parent.hovered;text:page.t("仅核对当前项目")+"  ·  F5"}
            onClicked:backend.configuration.refresh()
        }
    }
    RowLayout {
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:150;spacing:11
        GlassPanel {
            Layout.preferredWidth:Math.round(page.width*.39);Layout.minimumWidth:0;Layout.fillHeight:true
            ColumnLayout {
                anchors.fill:parent;anchors.margins:11;spacing:7
                TextField {
                    id:query;objectName:"repairQuery"
                    Layout.fillWidth:true;Layout.minimumWidth:40;implicitHeight:35
                    maximumLength:160;selectByMouse:true;leftPadding:10;rightPadding:clearQuery.visible?34:8
                    placeholderText:page.t("搜索症状或服务名")
                    font.pixelSize:Math.round(12*appearance.fontScale)
                    color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
                    enabled:!page.busy
                    onTextEdited:page.filter(page.view.group)
                    background:Rectangle {
                        radius:8;color:Qt.alpha(appearance.palette.overlay,.05)
                        border.color:query.activeFocus?appearance.accentColor:appearance.palette.line
                        Behavior on border.color {ColorAnimation{duration:Math.round(130*appearance.motionScale)}}
                    }
                    GlassButton {
                        id:clearQuery;objectName:"repairClear";visible:!!query.text
                        anchors.right:parent.right;anchors.rightMargin:4;anchors.verticalCenter:parent.verticalCenter
                        width:27;height:27;sideInset:4;quiet:true;iconName:"close"
                        Accessible.name:page.t("清空搜索")
                        onClicked:{query.clear();page.filter(page.view.group);query.forceActiveFocus()}
                    }
                    Connections {target:page.service;function onResetSearch(){query.clear()}}
                }
                ListView {
                    id:list;objectName:"repairList"
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:4
                    model:page.view.items;currentIndex:page.view.items.findIndex(r=>r.key===page.entry.key)
                    keyNavigationEnabled:false
                    onCurrentIndexChanged:if(currentIndex>=0)positionViewAtIndex(currentIndex,ListView.Contain)
                    Keys.onUpPressed:if(currentIndex>0)page.service.select(model[currentIndex-1].key)
                    Keys.onDownPressed:if(currentIndex+1<count)page.service.select(model[currentIndex+1].key)
                    ScrollBar.vertical:ScrollBar {width:5}
                    delegate:GlassButton {
                        id:row
                        required property var modelData
                        objectName:"guide_"+modelData.key
                        quiet:true;selected:page.entry.key===modelData.key
                        enabled:!page.busy||selected
                        height:Math.round(56*appearance.fontScale);width:Math.max(0,list.width-7)
                        Accessible.name:page.t(modelData.title)
                        onClicked:{page.service.select(modelData.key);list.forceActiveFocus()}
                        RowLayout {
                            anchors.fill:parent;anchors.margins:9;spacing:6
                            ColumnLayout {
                                Layout.fillWidth:true;Layout.minimumWidth:0;spacing:3
                                Copy {
                                    text:page.t(row.modelData.title);color:appearance.palette.text
                                    elide:Text.ElideRight;wrapMode:Text.NoWrap
                                    font.pixelSize:Math.round(13*appearance.fontScale)
                                }
                                Copy {
                                    text:page.t(row.modelData.tool)
                                    elide:Text.ElideRight;wrapMode:Text.NoWrap
                                }
                            }
                            LineIcon {
                                implicitWidth:15;implicitHeight:15;visible:row.modelData.warning||row.modelData.checked
                                name:row.modelData.warning?"info":"pulse"
                                ink:row.modelData.warning?appearance.palette.warning:appearance.primaryForeground
                                scale:1+row.iconTravel*.09
                            }
                        }
                        DarkTip {visible:parent.hovered;text:parent.Accessible.name}
                    }
                    Copy {
                        anchors.centerIn:parent;width:Math.max(0,parent.width-14);text:page.t("没有匹配项")
                        visible:!list.count;horizontalAlignment:Text.AlignHCenter
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:page.compact?13:17;spacing:10
                Flickable {
                    id:scroll;objectName:"guideDetails";Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                    contentWidth:width;contentHeight:facts.implicitHeight
                    ScrollBar.vertical:ScrollBar {
                        width:5;policy:scroll.contentHeight>scroll.height?ScrollBar.AlwaysOn:ScrollBar.AlwaysOff
                    }
                    readonly property string selected:(page.entry.key||"")+"|"+page.view.latest+"|"+page.view.paired
                    onSelectedChanged:contentY=0
                    ColumnLayout {
                        id:facts;width:Math.max(0,scroll.width-8);spacing:9
                        Heading {
                            text:page.t(page.entry.title||"修复指引")
                            font.pixelSize:Math.round(16*appearance.fontScale)
                        }
                        Copy {
                            visible:!!page.entry.key
                            text:(page.entry.build>10240?"Windows 10 ("+page.entry.build+"+) / 11":"Windows 10 / 11")+
                                "    ·    "+page.t("只读检查")
                            color:page.entry.supported?appearance.primaryForeground:appearance.palette.warning
                        }
                        Copy {text:page.t(page.entry.summary||"请选择要核对的症状。")}
                        ColumnLayout {
                            visible:!!page.view.latest
                            Layout.fillWidth:true;spacing:6
                            Heading {
                                text:page.view.paired?page.t("首次与本次")+"   "+page.view.baseline+" → "+page.view.latest:
                                     page.t(page.view.baseline?"首次核对":"本次读取")+"   "+page.view.latest
                            }
                            Repeater {
                                model:page.view.readings
                                delegate:RowLayout {
                                    id:reading
                                    required property var modelData
                                    Layout.fillWidth:true;spacing:6
                                    Copy {
                                        Layout.preferredWidth:Math.round(facts.width*.47)
                                        wrapMode:Text.WrapAnywhere
                                        text:(reading.modelData.source?reading.modelData.source+" · ":"")+page.t(reading.modelData.label)
                                    }
                                    Copy {
                                        Layout.preferredWidth:Math.round(facts.width*.47)
                                        horizontalAlignment:Text.AlignRight
                                        color:reading.modelData.unavailable?appearance.palette.warning:reading.modelData.changed?
                                              appearance.primaryForeground:appearance.palette.text
                                        text:(reading.modelData.changed?page.value(reading.modelData.previous)+" → ":"")+
                                             page.value(reading.modelData.value)
                                    }
                                }
                            }
                            Copy {
                                visible:page.view.paired
                                color:appearance.primaryForeground
                                text:page.view.count?page.t("变化项")+"   "+page.view.count:page.t("读数与首次一致")
                            }
                            Copy {
                                visible:!!page.entry.services
                                text:page.t("按需启动的服务可能处于停止状态。请结合原来的报错核对，勿仅凭状态调整启动方式。")
                            }
                        }
                        Heading {visible:!!page.entry.key;text:page.t("如何处理")}
                        Copy {visible:!!page.entry.key;text:page.t(page.entry.step)}
                        Heading {visible:!!page.entry.key;text:page.t("如何复核")}
                        Copy {visible:!!page.entry.key;text:page.t(page.entry.verify)}
                    }
                }
                Flow {
                    Layout.fillWidth:true
                    Layout.preferredHeight:implicitHeight
                    layoutDirection:Qt.RightToLeft
                    spacing:6;visible:!!page.entry.key
                    Action {
                        objectName:"repairTool";text:page.entry.tool||""
                        width:Math.min(implicitWidth,parent.width)
                        enabled:page.enabledGuide;iconName:page.compact?"":"external"
                        onClicked:page.service.act(page.entry.key,"system")
                    }
                    Action {
                        objectName:"repairDetail";text:page.entry.detail||""
                        width:Math.min(implicitWidth,parent.width)
                        enabled:page.enabledGuide
                        onClicked:page.service.act(page.entry.key,"detail")
                    }
                }
            }
        }
    }
    Copy {
        objectName:"repairMessage";text:page.t(page.view.message)
        color:page.view.warning?appearance.palette.warning:appearance.palette.muted
    }
}
