import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName:"hostsReviewPage"
    readonly property var service:backend.configuration.hosts
    readonly property var view:service.info
    readonly property var row:view.row
    readonly property var plan:view.plan
    readonly property var diff:view.comparison
    readonly property bool backups:view.mode==="backups"
    readonly property bool preview:!!plan.action
    readonly property bool locked:service.loading||backend.busy||preview
    readonly property bool write:backend.machineActionsAvailable
    readonly property bool compact:width<760*appearance.fontScale
    function t(label) {return appearance.localized(label||"",appearance.language)}
    function operation(action) {
        return t(action==="hosts-backup"?"备份 Hosts":action==="hosts-pause"?"暂停 Hosts 重复行":
                 action==="hosts-resume"?"恢复 Hosts 重复行":"账户备份")
    }
    function value(text) {return text===null||text===undefined?"—":text===""?t("空行"):text}
    spacing:9
    component Copy:Text {
        Layout.fillWidth:true;Layout.minimumWidth:0
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        font.pixelSize:Math.round(12*appearance.fontScale)
        color:appearance.palette.muted
    }
    component Raw:Copy {
        font.family:"Consolas";font.pixelSize:Math.round(13*appearance.fontScale)
        color:appearance.palette.text;wrapMode:Text.WrapAnywhere
    }
    component Action:GlassButton {
        implicitHeight:34;sideInset:page.compact?9:13
        enabled:!page.locked
    }
    component Tab:Action {
        required property string scope
        required property string label
        required property int count
        text:page.t(label)+"  "+count;translateLabel:false
        selected:page.view.mode===scope;quiet:!selected
        onClicked:page.service.filter(scope,query.text)
    }
    RowLayout {
        Layout.fillWidth:true;spacing:6
        Tab {objectName:"hostsAll";scope:"all";label:"原文";count:page.view.count}
        Tab {objectName:"hostsIssues";scope:"issues";label:"需核对";count:page.view.issues}
        Tab {objectName:"hostsBackups";scope:"backups";label:"备份";count:page.view.backups}
        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
        Action {
            objectName:"hostsBackup";text:"备份 Hosts";iconName:page.compact?"":"clock"
            enabled:!page.locked&&page.view.ready
            onClicked:page.service.preview("hosts-backup")
        }
    }
    RowLayout {
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:126;spacing:11
        GlassPanel {
            Layout.preferredWidth:Math.round(page.width*.44);Layout.minimumWidth:0;Layout.fillHeight:true
            ColumnLayout {
                anchors.fill:parent;anchors.margins:11;spacing:6
                TextField {
                    id:query;objectName:"hostsQuery";visible:!page.backups
                    Layout.fillWidth:true;Layout.minimumWidth:42;implicitHeight:33
                    enabled:!page.locked;selectByMouse:true;maximumLength:256
                    leftPadding:10;rightPadding:8;color:appearance.palette.text
                    placeholderText:page.t("查找地址、名称或注释")
                    placeholderTextColor:appearance.palette.muted
                    font.pixelSize:Math.round(12*appearance.fontScale)
                    onTextEdited:page.service.filter(page.view.mode,text)
                    background:Rectangle {
                        radius:8;color:Qt.alpha(appearance.palette.overlay,.05)
                        border.color:query.activeFocus?appearance.accentColor:appearance.palette.line
                        Behavior on border.color {ColorAnimation{duration:Math.round(130*appearance.motionScale)}}
                    }
                    Connections {target:page.service;function onResetSearch(){query.clear()}}
                }
                ListView {
                    id:list;objectName:"hostsRows"
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:3
                    model:page.view.rows;currentIndex:page.view.selected
                    keyNavigationEnabled:false
                    function track() {if(currentIndex>=0&&currentIndex<count)positionViewAtIndex(currentIndex,ListView.Contain)}
                    onCurrentIndexChanged:track()
                    onCountChanged:track()
                    Keys.onUpPressed:if(currentIndex>0)page.service.choose(currentIndex-1)
                    Keys.onDownPressed:if(currentIndex<count-1)page.service.choose(currentIndex+1)
                    ScrollBar.vertical:ScrollBar {width:5}
                    delegate:GlassButton {
                        id:entry
                        required property var modelData
                        required property int index
                        objectName:"hostLine_"+index
                        quiet:true;enabled:!page.locked||selected
                        selected:index===page.view.selected
                        height:Math.round(51*appearance.fontScale);width:Math.max(0,list.width-7)
                        Accessible.name:page.t(modelData.state)+" "+modelData.text
                        onClicked:{page.service.choose(index);list.forceActiveFocus()}
                        ColumnLayout {
                            anchors.fill:parent;anchors.margins:8;spacing:2
                            Copy {
                                wrapMode:Text.NoWrap;elide:Text.ElideRight
                                text:(entry.modelData.number?"#"+entry.modelData.number+"   ·   ":"")+page.t(entry.modelData.state)
                                color:entry.modelData.editable?appearance.primaryForeground:
                                      ["同名多地址","格式待核对"].includes(entry.modelData.state)?appearance.palette.warning:appearance.palette.muted
                            }
                            Raw {
                                wrapMode:Text.NoWrap;elide:Text.ElideRight
                                text:entry.modelData.text||"—"
                            }
                        }
                    }
                    Copy {
                        anchors.centerIn:parent;width:Math.max(0,parent.width-12)
                        text:page.service.loading?page.t("正在读取…"):page.t(page.backups?"尚无备份":"没有匹配项")
                        visible:!list.count;horizontalAlignment:Text.AlignHCenter
                    }
                }
                RowLayout {
                    Layout.fillWidth:true;visible:page.view.pages>1;spacing:5
                    Action {objectName:"hostsPrev";text:"‹";translateLabel:false;enabled:!page.locked&&page.view.number>1
                        Accessible.name:page.t("上一页");onClicked:page.service.step(-1)}
                    Copy {text:page.view.number+" / "+page.view.pages;horizontalAlignment:Text.AlignHCenter}
                    Action {objectName:"hostsNext";text:"›";translateLabel:false;enabled:!page.locked&&page.view.number<page.view.pages
                        Accessible.name:page.t("下一页");onClicked:page.service.step(1)}
                }
            }
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:page.compact?13:17;spacing:8
                Flickable {
                    id:scroll;Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                    contentWidth:width;contentHeight:details.implicitHeight
                    ScrollBar.vertical:ScrollBar {width:5}
                    readonly property string key:page.view.mode+"|"+(page.row.number||page.row.identity||"")+"|"+page.preview
                    onKeyChanged:contentY=0
                    ColumnLayout {
                        id:details;width:Math.max(0,scroll.width-9);spacing:9
                        Copy {
                            text:page.preview?page.operation(page.plan.action):page.backups?page.operation(page.diff.action):
                                page.row.number?"#"+page.row.number+"   ·   "+page.t(page.row.state):"Hosts"
                            font.pixelSize:Math.round(16*appearance.fontScale);font.weight:Font.DemiBold
                            color:appearance.palette.text
                        }
                        Copy {visible:!page.backups||page.preview;text:"%SystemRoot%\\System32\\drivers\\etc\\hosts"}
                        Raw {visible:!page.preview&&!page.backups&&!!page.row.number;text:page.value(page.row.text)}
                        Copy {
                            visible:!page.preview&&!page.backups&&!!page.row.first
                            text:page.t("保留位置")+"   #"+(page.row.first||"");color:appearance.primaryForeground
                        }
                        Copy {
                            visible:!page.preview&&!page.backups&&!!page.row.number&&!page.row.editable
                            text:page.t(page.row.state==="带暂停标记"?"在备份页选择与当前文件匹配的暂停记录，核对后恢复。":
                                        page.row.state==="同名多地址"?"同一名称指向多个地址。请核对用途，保留现有映射。":"仅供查看")
                        }
                        ColumnLayout {
                            visible:page.preview;Layout.fillWidth:true;spacing:7
                            Copy {
                                visible:!!page.plan.number
                                text:page.t("保留位置")+"   #"+(page.plan.first||"")+"     ·     "+page.t("变更行")+"   #"+(page.plan.number||"")
                            }
                            Copy {visible:!!page.plan.number;text:page.t("当前原文")}
                            Raw {visible:!!page.plan.number;text:page.plan.old||""}
                            Copy {visible:!!page.plan.number;text:page.t("变更后")}
                            Raw {visible:!!page.plan.number;text:page.plan.new||"";color:appearance.primaryForeground}
                            Copy {visible:!page.plan.number;text:page.t("总行数")+"   "+page.view.count}
                            Raw {text:"%LocalAppData%\\ClearSweep\\Backups\\Hosts"}
                        }
                        ColumnLayout {
                            visible:page.backups&&!page.preview&&!!page.diff.action
                            Layout.fillWidth:true;spacing:7
                            Copy {
                                text:page.t("总行数")+"   "+(page.diff.before||0)+" → "+(page.diff.now||0)+"     ·     "+
                                     page.t("不同位置")+"   "+(page.diff.count||0)
                            }
                            Copy {
                                text:page.t(page.diff.identical?"文件内容完全一致。":
                                     page.view.undo?"文件与暂停后完全一致，可预览恢复。":
                                     page.diff.count?"仅对照差异，不能用这份备份覆盖当前文件。":"行内容一致，编码标记或换行有变化。")
                                color:page.view.undo?appearance.primaryForeground:appearance.palette.muted
                            }
                            Repeater {
                                model:page.diff.rows||[]
                                delegate:ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth:true;spacing:4
                                    Copy {text:"#"+parent.modelData.number+"   ·   "+page.t("备份与当前")}
                                    Raw {text:"−  "+page.value(parent.modelData.original)}
                                    Raw {text:"+  "+page.value(parent.modelData.current);color:appearance.primaryForeground}
                                }
                            }
                        }
                        Copy {
                            visible:!page.write&&(!!page.row.editable||page.view.undo)
                            text:page.t("请使用未提权的单文件版执行变更。")
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth:true;spacing:5;visible:page.preview||page.write&&(page.view.undo||!!page.row.editable)
                    Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                    Action {
                        objectName:"hostsPause";text:"预览暂停";primary:true
                        visible:!page.preview&&!!page.row.editable
                        onClicked:page.service.preview("hosts-pause")
                    }
                    Action {
                        objectName:"hostsResume";text:"预览恢复";primary:true
                        visible:!page.preview&&page.view.undo
                        onClicked:page.service.preview("hosts-resume")
                    }
                    Action {
                        objectName:"hostsCancel";text:"取消";visible:page.preview;enabled:!page.service.loading
                        onClicked:page.service.confirm(false)
                    }
                    Action {
                        objectName:"hostsConfirm";text:page.plan.number?"申请授权":"确认备份";primary:true
                        visible:page.preview;enabled:!page.service.loading
                        onClicked:page.service.confirm(true)
                    }
                }
            }
        }
    }
    Copy {
        objectName:"hostsMessage";text:page.t(page.view.message)
        color:page.view.warning?appearance.palette.warning:appearance.palette.muted
    }
}
