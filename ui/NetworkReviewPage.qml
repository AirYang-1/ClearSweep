import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName:"networkReviewPage"
    readonly property var service:backend.configuration.network
    readonly property var stateView:service.info
    readonly property var selected:stateView.current
    readonly property var answer:stateView.report
    readonly property bool hosts:backend.configuration.current==="hosts"
    readonly property bool lookup:!hosts&&stateView.detail==="lookup"
    readonly property bool locked:backend.busy||service.loading||!!stateView.plan
    readonly property bool compact:width<760*appearance.fontScale
    spacing:10
    function t(label) {return appearance.localized(label||"",appearance.language)}
    function duration(ms) {return ms===0?"<1 ms":ms>0?ms+" ms":"—"}
    function speed(bits) {
        if(!bits)return t("未知")
        const unit=bits>=1000000000?1000000000:bits>=1000000?1000000:1000
        return (Math.round(bits*100/unit)/100)+(unit===1000000000?" Gbps":unit===1000000?" Mbps":" Kbps")
    }
    function addresses(items) {
        if(!items||!items.length)return "—"
        return stateView.visible?items.join("\n"):t("已隐藏")+"  ·  "+items.length
    }
    component Copy:Text {
        Layout.fillWidth:true;Layout.minimumWidth:0
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        font.pixelSize:Math.round(12*appearance.fontScale)
        color:appearance.palette.muted
    }
    component Title:Copy {
        font.pixelSize:Math.round(16*appearance.fontScale);font.weight:Font.DemiBold
        color:appearance.palette.text;wrapMode:Text.WrapAnywhere
    }
    component Field:ColumnLayout {
        property string label
        property string value
        property bool highlight:false
        Layout.fillWidth:true;spacing:3;visible:!!value
        Copy {text:parent.label}
        Copy {
            text:parent.value;wrapMode:Text.WrapAnywhere
            font.pixelSize:Math.round((parent.highlight?15:13)*appearance.fontScale)
            color:parent.highlight?appearance.primaryForeground:appearance.palette.text
        }
    }
    component Action:GlassButton {
        implicitHeight:35;sideInset:page.compact?9:13
        enabled:!page.locked
    }
    RowLayout {
        Layout.fillWidth:true;spacing:7
        Action {
            objectName:"adaptersTab";text:"网络接口";selected:!page.lookup&&!page.hosts;quiet:true
            onClicked:if(!selected)backend.configuration.open("network")
        }
        Action {
            objectName:"resolverTab";text:"名称解析";selected:page.lookup;quiet:true
            onClicked:if(!selected)backend.configuration.open("lookup")
        }
        Action {
            objectName:"hostsTab";text:"Hosts";selected:page.hosts;quiet:true
            onClicked:if(!selected)backend.configuration.open("hosts")
        }
        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
        Action {
            objectName:"networkSettings";text:"网络设置";iconName:page.compact?"":"external";quiet:true
            visible:!page.hosts
            onClicked:page.service.settings()
            DarkTip {visible:parent.hovered;text:page.t("打开 Windows 网络设置，在系统中选择网卡并核对 DNS。")}
        }
    }
    Loader {
        active:page.hosts;visible:active
        Layout.fillWidth:true;Layout.fillHeight:true
        sourceComponent:HostsReviewPage {}
    }
    RowLayout {
        visible:!page.lookup&&!page.hosts
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:150;spacing:12
        GlassPanel {
            Layout.preferredWidth:Math.round(page.width*.43);Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:12;spacing:8
                Copy {
                    text:page.t("本机接口")+"  ·  "+page.stateView.items.length
                    color:appearance.palette.text;font.weight:Font.DemiBold
                }
                ListView {
                    id:adapterList;objectName:"adapterList"
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:4
                    model:page.stateView.items;currentIndex:page.stateView.index
                    keyNavigationEnabled:false
                    Keys.onUpPressed:if(currentIndex>0)page.service.select(currentIndex-1)
                    Keys.onDownPressed:if(currentIndex+1<count)page.service.select(currentIndex+1)
                    onCurrentIndexChanged:if(currentIndex>=0)positionViewAtIndex(currentIndex,ListView.Contain)
                    ScrollBar.vertical:ScrollBar{width:5}
                    delegate:GlassButton {
                        id:adapter
                        required property var modelData
                        objectName:"netAdapter_"+modelData.index
                        width:Math.max(0,adapterList.width-7);height:Math.round(57*appearance.fontScale)
                        quiet:true;selected:modelData.index===page.stateView.index
                        enabled:!page.locked
                        Accessible.name:modelData.label||page.t(modelData.kind)
                        onClicked:{page.service.select(modelData.index);adapterList.forceActiveFocus()}
                        RowLayout {
                            anchors.fill:parent;anchors.margins:9;spacing:10
                            Rectangle {
                                implicitWidth:7;implicitHeight:7;radius:4
                                color:adapter.modelData.state==="up"?appearance.primaryForeground:appearance.palette.muted
                                opacity:adapter.modelData.state==="up"?1:.45
                                scale:1+adapter.iconTravel*.25
                            }
                            ColumnLayout {
                                Layout.fillWidth:true;Layout.minimumWidth:0;spacing:2
                                Copy {
                                    text:adapter.modelData.label||page.t("未命名")
                                    color:adapter.selected?appearance.primaryForeground:appearance.palette.text
                                    font.pixelSize:Math.round(13*appearance.fontScale);font.weight:Font.DemiBold
                                    wrapMode:Text.NoWrap;elide:Text.ElideMiddle
                                }
                                Copy {
                                    text:page.t(adapter.modelData.kind)+"  ·  "+page.t(adapter.modelData.status)
                                    wrapMode:Text.NoWrap;elide:Text.ElideRight
                                }
                            }
                        }
                        DarkTip {visible:parent.hovered&&!!adapter.modelData.label;text:adapter.modelData.label}
                    }
                    Copy {
                        anchors.centerIn:parent;width:Math.max(0,parent.width-8)
                        visible:!adapterList.count;horizontalAlignment:Text.AlignHCenter
                        text:page.service.loading?page.t("正在读取…"):page.t("没有匹配项")
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.minimumWidth:0;Layout.fillHeight:true
            ColumnLayout {
                anchors.fill:parent;anchors.margins:page.compact?14:18;spacing:12
                Title {
                    text:page.selected.label||page.t("网络接口")
                    maximumLineCount:2;elide:Text.ElideRight
                }
                Flickable {
                    id:info;clip:true;Layout.fillWidth:true;Layout.fillHeight:true
                    contentWidth:width;contentHeight:facts.implicitHeight
                    ScrollBar.vertical:ScrollBar{width:5}
                    property int activeIndex:page.stateView.index
                    onActiveIndexChanged:contentY=0
                    ColumnLayout {
                        id:facts;width:Math.max(0,info.width-8);spacing:12
                        visible:page.stateView.index>=0
                        RowLayout {
                            Layout.fillWidth:true;spacing:8
                            Field {label:page.t("链路速率");value:page.speed(page.selected.speed);highlight:true}
                            Field {label:"DHCP · IPv4";value:page.t(page.selected.dhcp===true?"已启用":page.selected.dhcp===false?"已禁用":"未知")}
                        }
                        Field {objectName:"netAddresses";label:"IP";value:page.addresses(page.selected.addresses)}
                        Field {label:page.t("网关");value:page.addresses(page.selected.gateways)}
                        Field {label:page.t("DNS 服务器");value:page.addresses(page.selected.dns)}
                        Copy {visible:!!page.selected.partial;text:page.t("该接口部分属性不可用。");color:appearance.palette.warning}
                    }
                }
                Action {
                    objectName:"revealNetwork";visible:page.stateView.index>=0
                    Layout.alignment:Qt.AlignRight;iconName:"eye"
                    text:page.stateView.visible?"隐藏地址":"显示地址"
                    onClicked:page.service.reveal()
                }
            }
        }
    }
    GlassPanel {
        visible:page.lookup
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:165
        ColumnLayout {
            anchors.fill:parent;anchors.margins:page.compact?15:20;spacing:13
            RowLayout {
                visible:!page.stateView.plan
                Layout.fillWidth:true;spacing:7
                TextField {
                    id:host;objectName:"networkHost"
                    Layout.fillWidth:true;Layout.minimumWidth:95
                    implicitHeight:37;leftPadding:12;rightPadding:10
                    maximumLength:254;selectByMouse:true;enabled:!page.locked
                    color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
                    font.pixelSize:Math.round(13*appearance.fontScale)
                    placeholderText:page.t("输入一个域名")
                    onTextEdited:page.service.edit(text)
                    onAccepted:if(text.trim())page.service.preview("resolve")
                    background:Rectangle {
                        radius:8;color:Qt.alpha(appearance.palette.overlay,.06)
                        border.color:host.activeFocus?appearance.accentColor:appearance.palette.line
                        Behavior on border.color {ColorAnimation{duration:Math.round(130*appearance.motionScale)}}
                    }
                    Connections {target:page.service;function onResetSearch(){host.clear()}}
                }
                Action {
                    objectName:"networkResolve";text:"仅解析";primary:true
                    enabled:!page.locked&&!!host.text.trim()
                    onClicked:page.service.preview("resolve")
                }
                Action {
                    objectName:"networkEcho";text:"解析与延迟";enabled:!page.locked&&!!host.text.trim()
                    onClicked:page.service.preview("echo")
                }
            }
            Flickable {
                id:resultList;clip:true
                Layout.fillWidth:true;Layout.fillHeight:true
                contentWidth:width;contentHeight:results.implicitHeight
                property string screen:page.stateView.plan+"|"+(page.answer.host||"")
                onScreenChanged:contentY=0
                ScrollBar.vertical:ScrollBar{width:5}
                ColumnLayout {
                    id:results;width:Math.max(0,resultList.width-9);spacing:15
                    ColumnLayout {
                        Layout.fillWidth:true;visible:!!page.stateView.plan;spacing:12
                        Title {
                            text:page.t(page.stateView.plan==="clear"?"刷新 DNS 缓存":
                                        page.stateView.plan==="echo"?"解析与延迟":"仅解析")
                        }
                        Field {label:page.t("实际查询域名");value:page.stateView.host;highlight:true}
                        Field {label:page.t("操作账户");value:backend.accountLabel}
                        Copy {text:page.t("操作历史只记录缓存刷新结果。域名、网卡和解析结果不会写入历史。")}
                    }
                    ColumnLayout {
                        Layout.fillWidth:true;visible:!page.stateView.plan&&!page.answer.host;spacing:13
                        Title {text:page.t("单域名检查")}
                        Copy {text:page.t("仅解析会列出 Windows 返回的地址和解析耗时。要测量网络往返时间，请另选「解析与延迟」。")}
                        Copy {text:page.t("使用当前系统路由和解析设置。只在确认后查询，按 F5 不会重复请求。")}
                    }
                    ColumnLayout {
                        Layout.fillWidth:true;visible:!page.stateView.plan&&!!page.answer.host;spacing:13
                        Title {text:page.answer.host||""}
                        RowLayout {
                            Layout.fillWidth:true;spacing:16
                            Field {
                                label:page.t("系统解析耗时")
                                value:page.t(page.answer.lookupText)+"   ·   "+page.duration(page.answer.lookupMs)
                                highlight:page.answer.lookup==="ok"
                            }
                            Field {
                                label:page.t("单次往返延迟")
                                value:page.answer.echo==="ok"?page.duration(page.answer.echoMs):page.t(page.answer.echoText)
                                highlight:page.answer.echo==="ok"
                            }
                        }
                        Field {label:page.t("回显目标");value:page.answer.address||""}
                        Field {objectName:"lookupAnswers";label:page.t("系统返回的地址");value:(page.answer.answers||[]).join("\n")}
                    }
                }
            }
            RowLayout {
                Layout.fillWidth:true;spacing:8
                Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                Action {
                    objectName:"clearDns";text:"刷新 DNS 缓存";visible:!page.stateView.plan
                    quiet:true;iconName:"refresh";onClicked:page.service.preview("clear")
                }
                Action {
                    objectName:"networkCancel";text:"取消";visible:!!page.stateView.plan
                    enabled:!page.service.loading;onClicked:page.service.confirm(false)
                }
                Action {
                    objectName:"networkConfirm";visible:!!page.stateView.plan;primary:true
                    text:page.stateView.plan==="clear"?"确认刷新":"确认查询"
                    enabled:!page.service.loading;onClicked:page.service.confirm(true)
                }
            }
        }
    }
    Copy {
        objectName:"networkMessage"
        visible:!page.hosts
        text:page.t(page.stateView.message||"按 F5 重新读取本机接口。")
        color:page.stateView.warning?appearance.palette.warning:appearance.palette.muted
    }
}
