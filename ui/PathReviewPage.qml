import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "pathReviewPage"
    readonly property var model: backend.configuration.paths
    readonly property var dataView: model.info
    readonly property var row: dataView.selected
    readonly property var plan: dataView.preview
    readonly property bool compact: width < 760 * appearance.fontScale
    readonly property bool locked: model.loading || backend.busy || dataView.review
    function t(key) {return appearance.localized(key||"",appearance.language)}
    function state(item) {return item.repeat && item.state==="目录存在" ? "重复目录":item.state}
    spacing: 10

    component LabelText: Text {
        Layout.fillWidth:true;Layout.minimumWidth:0
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        font.pixelSize:Math.round(12*appearance.fontScale)
        color:appearance.palette.muted
    }
    component Action: GlassButton {
        implicitHeight:35;sideInset:page.compact?9:13
        enabled:!page.locked
    }
    component ValueField: ColumnLayout {
        property string label
        property string value
        Layout.fillWidth:true;spacing:4;visible:!!value
        LabelText {text:parent.label}
        LabelText {
            text:parent.value;wrapMode:Text.WrapAnywhere;color:appearance.palette.text
            font.pixelSize:Math.round(13*appearance.fontScale)
        }
    }
    Connections {
        target:page.model
        function onResetSearch(){query.clear()}
    }

    RowLayout {
        Layout.fillWidth:true;spacing:7
        Action {
            objectName:"pathUser";quiet:true;selected:!page.dataView.system
            text:page.t("用户 PATH")+"  "+page.dataView.count;translateLabel:false
            onClicked:page.model.scope(false)
        }
        Action {
            objectName:"pathSystem";quiet:true;selected:page.dataView.system
            text:page.t("系统 PATH")+"  "+page.dataView.systemCount;translateLabel:false
            onClicked:page.model.scope(true)
        }
        Item {Layout.fillWidth:true;Layout.minimumWidth:0}
        Action {
            objectName:"pathNative";text:"系统属性";iconName:page.compact?"":"external";quiet:true
            onClicked:page.model.properties()
            DarkTip {visible:parent.hovered;text:page.t("打开 Windows 高级系统属性，在其中查看其他环境变量。")}
        }
        Action {
            objectName:"pathUndo";text:"预览恢复";iconName:page.compact?"":"clock"
            enabled:page.dataView.available&&!page.dataView.system&&!page.locked
            onClicked:page.model.preview(true)
            DarkTip {visible:parent.hovered;text:page.t("查找与当前用户 PATH 匹配的最近一份本地备份。")}
        }
    }
    RowLayout {
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:145;spacing:12
        GlassPanel {
            Layout.preferredWidth:Math.round(page.width*.45);Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:12;spacing:8
                LabelText {
                    visible:page.dataView.review
                    text:page.t("原始顺序")+"  ·  "+page.t(page.plan.restore?"将恢复":"待移除")+"  #"+(page.plan.number||"")
                    color:appearance.primaryForeground
                }
                RowLayout {
                    visible:!page.dataView.review
                    Layout.fillWidth:true;spacing:6
                    TextField {
                        id:query;objectName:"pathSearch"
                        Layout.fillWidth:true;Layout.minimumWidth:50
                        implicitHeight:35;leftPadding:10;rightPadding:8
                        maximumLength:256;selectByMouse:true;enabled:!page.locked
                        color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
                        font.pixelSize:Math.round(12*appearance.fontScale)
                        placeholderText:page.t("查找路径")
                        onTextEdited:page.model.filter(text,page.dataView.issues)
                        background:Rectangle {
                            radius:8;color:Qt.alpha(appearance.palette.overlay,.05)
                            border.color:query.activeFocus?appearance.accentColor:appearance.palette.line
                            Behavior on border.color { ColorAnimation{duration:Math.round(130*appearance.motionScale)} }
                        }
                    }
                    Action {
                        objectName:"pathProblems";text:"仅需核对";selected:page.dataView.issues
                        onClicked:page.model.filter(query.text,!page.dataView.issues)
                    }
                }
                ListView {
                    id:entries;objectName:"pathRows"
                    Layout.fillWidth:true;Layout.fillHeight:true
                    clip:true;spacing:3;model:page.dataView.rows
                    keyNavigationEnabled:false
                    currentIndex:page.dataView.rows.findIndex(r=>r.key===page.row.key)
                    onCurrentIndexChanged:if(currentIndex>=0)positionViewAtIndex(currentIndex,ListView.Contain)
                    Keys.onUpPressed:if(currentIndex>0)page.model.select(model[currentIndex-1].key)
                    Keys.onDownPressed:if(currentIndex+1<count)page.model.select(model[currentIndex+1].key)
                    ScrollBar.vertical:ScrollBar {width:5}
                    delegate:GlassButton {
                        id:rowButton
                        required property var modelData
                        objectName:"path_"+modelData.key
                        width:Math.max(0,entries.width-7);height:Math.round(55*appearance.fontScale)
                        selected:page.row.key===modelData.key;quiet:true
                        enabled:!page.locked||selected||page.dataView.review
                        hoverEnabled:!page.locked
                        Accessible.name:modelData.raw||page.t(modelData.state)
                        onClicked:{page.model.select(modelData.key);entries.forceActiveFocus()}
                        RowLayout {
                            anchors.fill:parent;anchors.margins:9;spacing:9
                            LabelText {
                                Layout.fillWidth:false;Layout.preferredWidth:Math.round(24*appearance.fontScale)
                                text:rowButton.modelData.number
                                font.family:"Consolas";horizontalAlignment:Text.AlignRight
                            }
                            ColumnLayout {
                                Layout.fillWidth:true;Layout.minimumWidth:0;spacing:2
                                LabelText {
                                    text:rowButton.modelData.name||page.t(rowButton.modelData.state)
                                    color:rowButton.selected?appearance.primaryForeground:appearance.palette.text
                                    font.pixelSize:Math.round(13*appearance.fontScale);font.weight:Font.DemiBold
                                    elide:Text.ElideMiddle;wrapMode:Text.NoWrap
                                }
                                LabelText {
                                    text:page.t(page.state(rowButton.modelData))
                                    color:page.dataView.review?(rowButton.selected?appearance.primaryForeground:appearance.palette.muted):
                                             rowButton.modelData.state!=="目录存在"?appearance.palette.warning:
                                             rowButton.modelData.repeat?appearance.primaryForeground:appearance.palette.muted
                                    elide:Text.ElideRight;wrapMode:Text.NoWrap
                                }
                            }
                            LineIcon {
                                implicitWidth:16;implicitHeight:16
                                name:page.dataView.review?(rowButton.selected?"layers":"folder"):
                                     rowButton.modelData.canRemove?"layers":rowButton.modelData.state==="目录存在"?"folder":"info"
                                ink:rowButton.selected?appearance.primaryForeground:appearance.palette.muted
                                scale:1+rowButton.iconTravel*.08
                            }
                        }
                        DarkTip {visible:parent.hovered&&!!rowButton.modelData.raw;text:rowButton.modelData.raw}
                    }
                    LabelText {
                        anchors.centerIn:parent;width:Math.max(0,parent.width-12)
                        text:page.model.loading?page.t("正在读取…"):page.t("没有匹配项")
                        visible:!entries.count;horizontalAlignment:Text.AlignHCenter
                    }
                }
            }
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:page.compact?14:18;spacing:10
                Flickable {
                    id:scroll
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                    contentWidth:width;contentHeight:facts.implicitHeight
                    ScrollBar.vertical:ScrollBar {width:5}
                    readonly property string pageKey:(page.row.key||"")+"|"+page.dataView.review
                    onPageKeyChanged:contentY=0
                    ColumnLayout {
                        id:facts;width:Math.max(0,scroll.width-8);spacing:11
                        LabelText {
                            text:page.dataView.review?page.t(page.plan.restore?"恢复用户 PATH":"移除用户 PATH 重复项"):
                                page.t(page.dataView.system?"系统 PATH":"用户 PATH")+(page.row.key?"   ·   #"+page.row.number:"")
                            color:appearance.palette.text;font.weight:Font.DemiBold
                            font.pixelSize:Math.round(16*appearance.fontScale)
                        }
                        RowLayout {
                            Layout.fillWidth:true;spacing:10
                            LabelText {
                                text:page.dataView.system?page.t("所有用户"):backend.accountLabel
                                elide:Text.ElideMiddle;wrapMode:Text.NoWrap
                                HoverHandler {id:accountHover}
                                DarkTip {visible:accountHover.hovered&&parent.truncated;text:parent.text}
                            }
                            LabelText {
                                Layout.fillWidth:false;visible:!!page.dataView.kind
                                text:page.dataView.kind;font.pixelSize:Math.round(11*appearance.fontScale)
                                font.family:"Consolas";wrapMode:Text.NoWrap
                            }
                        }
                        ValueField {
                            label:page.dataView.review?page.t(page.plan.restore?"恢复位置":"移除位置")+"   #"+page.plan.number:page.t("原始条目")
                            value:(page.dataView.review?page.plan.original:page.row.raw)||""
                        }
                        ValueField {
                            label:page.t("变量展开后")
                            value:!page.dataView.review&&page.row.expanded!==page.row.raw?page.row.expanded||"":""
                        }
                        ValueField {
                            label:page.t("保留位置")
                            value:page.dataView.review?page.t("用户 PATH")+"   #"+page.plan.first:
                               page.row.repeat?page.t(page.row.repeatScope)+"   #"+page.row.repeat:""
                        }
                        ValueField {
                            label:page.t("条目总数")
                            value:page.dataView.review?page.plan.oldCount+"   →   "+page.plan.newCount:""
                        }
                        LabelText {
                            visible:page.dataView.review||!!page.row.key
                            text:page.dataView.review?page.t(page.plan.restore?"恢复备份中的顺序和原值，其他变量保持不变。":
                                "先保存本账户可恢复的原值，再移除这一条重复记录。不删除文件。"):page.t(page.row.reason)
                        }
                        ValueField {
                            label:page.t("备份编号")
                            value:page.dataView.review?page.plan.backup||"":""
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth:true;spacing:6
                    Item {Layout.fillWidth:true;Layout.minimumWidth:0}
                    Action {
                        objectName:"pathPreview";text:"预览移除";primary:true
                        visible:!page.dataView.review&&!!page.row.canRemove
                        onClicked:page.model.preview(false)
                    }
                    Action {
                        objectName:"pathCancel";text:"取消"
                        visible:page.dataView.review;enabled:!page.model.loading
                        onClicked:page.model.confirm(false)
                    }
                    Action {
                        objectName:"pathConfirm";text:page.plan.restore?"确认恢复":"备份并移除"
                        visible:page.dataView.review;enabled:!page.model.loading;primary:true
                        onClicked:page.model.confirm(true)
                    }
                }
            }
        }
    }
    LabelText {
        objectName:"pathMessage"
        text:page.t(page.dataView.message||"按 F5 读取保存的 PATH，其他变量不会列出。")
        color:page.dataView.warning?appearance.palette.warning:appearance.palette.muted
    }
}
