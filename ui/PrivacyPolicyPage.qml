import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id:page
    objectName:"privacyPolicyPage"
    readonly property var service:backend.configuration.privacyPolicy
    readonly property var view:service.info
    readonly property var current:view.row
    readonly property bool busy:service.loading||backend.busy
    readonly property bool compact:width<760*appearance.fontScale
    function t(key){return appearance.localized(key||"",appearance.language)}
    function filter(key,active){service.filter(key,query.text,active)}
    spacing:10
    component Copy:Text {
        Layout.minimumWidth:0;Layout.fillWidth:true
        font.pixelSize:Math.round(12*appearance.fontScale)
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        color:appearance.palette.muted
    }
    component Action:GlassButton {
        implicitHeight:35;sideInset:page.compact?9:13
        enabled:!page.busy
    }
    component Group:Action {
        required property string group
        selected:page.view.group===group;quiet:!selected
        onClicked:page.filter(group,page.view.focused)
    }
    RowLayout {
        spacing:6;Layout.fillWidth:true
        Group {objectName:"policyAll";text:"全部";group:"all"}
        Group {objectName:"policyWindows";text:"Windows";group:"windows"}
        Group {objectName:"policyOffice";text:"Office";group:"office"}
        Group {objectName:"policyBrowsers";text:"浏览器";group:"browser"}
        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
        Action {
            objectName:"policyFocus";text:page.t("登记与异常")+"   "+page.view.found
            translateLabel:false;selected:page.view.focused;quiet:!selected
            onClicked:page.filter(page.view.group,!page.view.focused)
            DarkTip {visible:parent.hovered;text:page.t("仅列出有登记、取值不同或无法完整核对的策略。")}
        }
    }
    RowLayout {
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:150;spacing:12
        GlassPanel {
            Layout.preferredWidth:Math.round(page.width*.42);Layout.minimumWidth:0;Layout.fillHeight:true
            ColumnLayout {
                anchors.fill:parent;anchors.margins:11;spacing:7
                TextField {
                    id:query;objectName:"policyQuery"
                    Layout.fillWidth:true;Layout.minimumWidth:40;implicitHeight:35
                    maximumLength:160;selectByMouse:true;leftPadding:10;rightPadding:clearQuery.visible?35:8
                    placeholderText:page.t("搜索软件、策略或值名")
                    font.pixelSize:Math.round(12*appearance.fontScale)
                    color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
                    enabled:!page.busy
                    onTextEdited:page.filter(page.view.group,page.view.focused)
                    background:Rectangle {
                        radius:8;color:Qt.alpha(appearance.palette.overlay,.05)
                        border.color:query.activeFocus?appearance.accentColor:appearance.palette.line
                        Behavior on border.color {ColorAnimation{duration:Math.round(130*appearance.motionScale)}}
                    }
                    Connections {target:page.service;function onResetSearch(){query.clear()}}
                    GlassButton {
                        id:clearQuery;objectName:"policyClear";visible:!!query.text
                        anchors.right:parent.right;anchors.rightMargin:4;anchors.verticalCenter:parent.verticalCenter
                        width:27;height:27;sideInset:4;quiet:true;iconName:"close"
                        Accessible.name:page.t("清空搜索")
                        onClicked:{query.clear();page.filter(page.view.group,page.view.focused);query.forceActiveFocus()}
                    }
                }
                ListView {
                    id:list;objectName:"policyRows"
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:3
                    model:page.view.items;currentIndex:page.view.index;keyNavigationEnabled:false
                    onCurrentIndexChanged:if(currentIndex>=0)positionViewAtIndex(currentIndex,ListView.Contain)
                    Keys.onUpPressed:if(currentIndex>0)page.service.select(currentIndex-1)
                    Keys.onDownPressed:if(currentIndex<count-1)page.service.select(currentIndex+1)
                    ScrollBar.vertical:ScrollBar{width:5}
                    delegate:GlassButton {
                        id:entry
                        required property var modelData
                        required property int index
                        objectName:"policy_"+modelData.code
                        quiet:true;enabled:!page.busy;selected:page.view.index===index
                        height:Math.round(57*appearance.fontScale);width:Math.max(0,list.width-7)
                        Accessible.name:modelData.product+" "+page.t(modelData.title)+" "+page.t(modelData.tag)
                        onClicked:{page.service.select(index);list.forceActiveFocus()}
                        RowLayout {
                            anchors.fill:parent;anchors.margins:9;spacing:9
                            LineIcon {
                                implicitWidth:16;implicitHeight:16
                                name:entry.modelData.product==="Windows"?"apps":entry.modelData.product==="Office"?"file":"eye"
                                ink:entry.selected?appearance.primaryForeground:appearance.palette.muted
                                scale:1+entry.iconTravel*.09
                            }
                            ColumnLayout {
                                Layout.fillWidth:true;Layout.minimumWidth:0;spacing:3
                                Copy {
                                    text:page.t(entry.modelData.title);color:appearance.palette.text
                                    elide:Text.ElideRight;wrapMode:Text.NoWrap
                                    font.pixelSize:Math.round(13*appearance.fontScale)
                                }
                                Copy {
                                    text:entry.modelData.product+"  ·  "+page.t(entry.modelData.tag)
                                    color:entry.modelData.problem||entry.modelData.mixed?appearance.palette.warning:
                                          entry.modelData.present?appearance.primaryForeground:appearance.palette.muted
                                    elide:Text.ElideRight;wrapMode:Text.NoWrap
                                }
                            }
                        }
                        DarkTip {visible:parent.hovered;text:parent.Accessible.name}
                    }
                    Copy {
                        anchors.centerIn:parent;width:Math.max(0,parent.width-14)
                        text:page.t(page.service.loading?"正在读取…":"没有匹配项")
                        visible:!list.count;horizontalAlignment:Text.AlignHCenter
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:page.compact?14:18;spacing:10
                Flickable {
                    id:scroll;Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                    contentWidth:width;contentHeight:facts.implicitHeight
                    ScrollBar.vertical:ScrollBar {
                        width:5;policy:scroll.contentHeight>scroll.height?ScrollBar.AlwaysOn:ScrollBar.AlwaysOff
                    }
                    readonly property string selected:page.current.code||""
                    onSelectedChanged:contentY=0
                    ColumnLayout {
                        id:facts;width:Math.max(0,scroll.width-8);spacing:10
                        Copy {
                            text:page.current.code?(page.t(page.current.title).startsWith(page.current.product)?"":page.current.product+"   ·   ")+
                                page.t(page.current.title):page.t("隐私策略")
                            font.pixelSize:Math.round(16*appearance.fontScale);font.weight:Font.DemiBold
                            color:appearance.palette.text
                        }
                        Copy {
                            visible:!!page.current.code;text:page.current.name||""
                            font.family:"Consolas";wrapMode:Text.WrapAnywhere;color:appearance.primaryForeground
                        }
                        Copy {
                            visible:!!page.current.mixed
                            text:page.t("来源取值不同。请在软件中核对适用的策略和优先级。")
                            color:appearance.palette.warning
                        }
                        Copy {
                            visible:!page.current.code
                            text:page.t(page.view.focused?"当前范围没有匹配项。可取消筛选，查看尚未登记的策略。":"请选择一项策略核对来源。")
                        }
                        Repeater {
                            model:page.current.sources||[]
                            delegate:ColumnLayout {
                                id:source
                                required property var modelData
                                Layout.fillWidth:true;spacing:4
                                RowLayout {
                                    Layout.fillWidth:true;spacing:8
                                    Copy {text:page.t(source.modelData.title);Layout.maximumWidth:Math.round(facts.width*.42)}
                                    Copy {
                                        text:page.t(source.modelData.meaning)+(source.modelData.raw!==""?"  ·  "+source.modelData.raw:"")
                                        horizontalAlignment:Text.AlignRight
                                        color:source.modelData.problem?appearance.palette.warning:
                                              source.modelData.present?appearance.palette.text:appearance.palette.muted
                                    }
                                }
                                Copy {
                                    text:source.modelData.path;wrapMode:Text.WrapAnywhere
                                    font.family:"Consolas";font.pixelSize:Math.round(11*appearance.fontScale)
                                }
                                Copy {
                                    visible:source.modelData.lists;color:appearance.primaryForeground
                                    text:page.t("有应用例外名单，未读取名单内容。")
                                }
                            }
                        }
                        Copy {visible:!!page.current.code;text:page.t(page.current.note)}
                        Copy {
                            visible:page.current.product==="Office"
                            text:page.t("Office → 文件 → 帐户 → 帐户隐私 → 管理设置")
                            color:appearance.primaryForeground
                        }
                        Copy {
                            visible:!!page.current.portal
                            text:page.t("在对应浏览器中核对")+"   "+(page.current.portal||"")
                            color:appearance.primaryForeground
                        }
                    }
                }
                RowLayout {
                    visible:!!page.current.code;Layout.fillWidth:true;spacing:6
                    Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                    Action {
                        objectName:"policyCopy";visible:!!page.current.portal
                        iconName:page.compact?"":"copy";text:"复制地址"
                        onClicked:page.service.use(page.current.code,"copy")
                        DarkTip {visible:parent.hovered;text:page.current.portal||""}
                    }
                    Action {
                        objectName:"policyOpen";text:page.current.product==="Windows"?"系统设置":"官方说明"
                        iconName:page.compact?"":"external";primary:true
                        onClicked:page.service.use(page.current.code,"open")
                    }
                }
            }
        }
    }
    Copy {
        objectName:"policyMessage";text:page.t(page.view.message)
        color:page.view.warning?appearance.palette.warning:appearance.palette.muted
    }
}
