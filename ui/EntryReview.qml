import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dialog
    objectName:"entryReviewDialog"
    parent:Overlay.overlay;anchors.centerIn:parent
    width:Math.min(904,parent.width-40)
    height:Math.min(590,parent.height-46)
    modal:true;focus:true;padding:22
    readonly property var service:backend.entryReview
    readonly property var view:service.info
    readonly property bool locked:view.review||view.loading||view.saved
    readonly property bool compact:width<810*appearance.fontScale
    closePolicy:view.saving?Popup.NoAutoClose:Popup.CloseOnEscape
    Overlay.modal:Rectangle {color:"#99060609";radius:18}
    function t(text) {return appearance.localized(text||"",appearance.language)}
    Connections {
        target:dialog.service
        function onPresented(){dialog.open()}
        function onChanged(){
            if(!dialog.service.active&&dialog.visible)dialog.close()
            if(note.text!==dialog.view.note)note.text=dialog.view.note
        }
    }
    onAboutToHide:service.dismiss()
    component Caption: Text {
        Layout.fillWidth:true;Layout.minimumWidth:0
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        color:appearance.palette.muted;font.pixelSize:Math.round(12*appearance.fontScale)
    }
    component ButtonItem: GlassButton {
        enabled:!dialog.view.loading
        implicitHeight:36;sideInset:dialog.compact?10:14
    }
    component Field: ColumnLayout {
        property string label
        property string value
        visible:!!value;spacing:3;Layout.fillWidth:true
        Caption {text:parent.label}
        Caption {
            text:parent.value;color:appearance.palette.text;wrapMode:Text.WrapAnywhere
            font.family:parent.label==="SHA-256"?"Consolas":"Microsoft YaHei UI"
            font.pixelSize:parent.label==="SHA-256"?Math.min(12,Math.round(11*appearance.fontScale)):Math.round(12*appearance.fontScale)
        }
    }
    contentItem:ColumnLayout {
        spacing:14
        RowLayout {
            Layout.fillWidth:true;spacing:12
            LineIcon {implicitWidth:25;implicitHeight:25;name:"power";ink:appearance.primaryForeground}
            ColumnLayout {
                Layout.fillWidth:true;spacing:4
                Caption {
                    text:dialog.t("登录启动快捷方式")
                    font.pixelSize:Math.round(20*appearance.fontScale);font.weight:Font.DemiBold
                    color:appearance.palette.text
                }
                Caption {
                    text:dialog.t("操作账户")+"  ·  "+backend.accountLabel
                    elide:Text.ElideMiddle;maximumLineCount:1
                }
            }
            ButtonItem {
                objectName:"entryReload";iconName:"refresh";text:"重新核对";quiet:true
                visible:!dialog.view.review&&!dialog.view.saved
                onClicked:dialog.service.reload()
            }
            ButtonItem {
                objectName:"entryDismiss";iconName:"close";quiet:true;sideInset:9
                Accessible.name:dialog.t("关闭");enabled:!dialog.view.saving
                onClicked:dialog.close()
                DarkTip {visible:parent.hovered;text:dialog.t("关闭")}
            }
        }
        RowLayout {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:100;spacing:12
            GlassPanel {
                Layout.preferredWidth:Math.min(300,Math.round(dialog.width*.32))
                Layout.fillHeight:true;Layout.minimumWidth:0
                ColumnLayout {
                    anchors.fill:parent;anchors.margins:12;spacing:10
                    Caption {
                        text:dialog.t("本机适用应用")+"  ·  "+dialog.view.rows.length
                        font.weight:Font.Medium;color:appearance.palette.text
                    }
                    ListView {
                        id:appList;objectName:"entryApps"
                        Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:4
                        property int rowHeight:Math.round(56*appearance.fontScale)
                        model:dialog.view.rows
                        currentIndex:dialog.view.rows.findIndex(r=>r.key===dialog.view.key)
                        keyNavigationEnabled:false
                        onCurrentIndexChanged: if(currentIndex>=0)positionViewAtIndex(currentIndex,ListView.Contain)
                        ScrollBar.vertical:ScrollBar{width:5}
                        delegate:GlassButton {
                            id:appRow
                            required property var modelData
                            required property int index
                            objectName:"entryApp_"+modelData.key
                            width:Math.max(0,appList.width-7);height:appList.rowHeight
                            selected:modelData.key===dialog.view.key;quiet:true
                            enabled:!dialog.locked||selected
                            Accessible.name:modelData.title
                            onClicked:dialog.service.select(modelData.key)
                            RowLayout {
                                anchors.fill:parent;anchors.margins:8;spacing:9
                                LineIcon {
                                    name:appRow.modelData.reason?"info":appRow.modelData.managed||(dialog.view.saved&&appRow.selected)?"check":"apps"
                                    ink:appRow.selected?appearance.primaryForeground:appearance.palette.muted
                                    implicitWidth:19;implicitHeight:19;scale:1+appRow.iconTravel*.08
                                }
                                ColumnLayout {
                                    Layout.fillWidth:true;spacing:2
                                    Caption {
                                        text:appRow.modelData.title;wrapMode:Text.NoWrap;elide:Text.ElideRight
                                        font.pixelSize:Math.round(13*appearance.fontScale);font.weight:Font.DemiBold
                                        color:appRow.selected?appearance.primaryForeground:appearance.palette.text
                                    }
                                    Caption {
                                        text:dialog.t(appRow.modelData.reason?"需核对":appRow.modelData.managed||(dialog.view.saved&&appRow.selected)?"已创建":"可预览")
                                        wrapMode:Text.NoWrap;elide:Text.ElideRight
                                    }
                                }
                            }
                            DarkTip {visible:appRow.hovered;text:appRow.modelData.title+(appRow.modelData.reason?"\n"+dialog.t(appRow.modelData.reason):"")}
                        }
                    }
                }
                SelectionMarker {
                    x:4
                    y:appList.y+appList.parent.y+appList.originY-appList.contentY+appList.currentIndex*(appList.rowHeight+appList.spacing)+(appList.rowHeight-height)/2
                    visible:appList.currentIndex>=0&&y>appList.y+appList.parent.y&&y+height<parent.height-10
                }
            }
            GlassPanel {
                Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumWidth:0
                Flickable {
                    id:details
                    anchors.fill:parent;anchors.margins:16;clip:true
                    contentWidth:width;contentHeight:facts.implicitHeight
                    ScrollBar.vertical:ScrollBar{width:5}
                    property string anchorKey:dialog.view.key+"|"+dialog.view.review+"|"+dialog.view.saved
                    onAnchorKeyChanged:contentY=0
                    ColumnLayout {
                        id:facts;width:Math.max(0,details.width-9);spacing:11
                        Caption {
                            text:dialog.view.title||dialog.t("受支持的桌面应用")
                            font.pixelSize:Math.round(17*appearance.fontScale);font.weight:Font.DemiBold
                            color:appearance.palette.text
                        }
                        Caption {
                            visible:!dialog.view.title
                            text:dialog.t("只识别标准安装目录中的受支持应用。不会执行脚本、接受命令参数或修改其他软件的启动项。")
                        }
                        Field {label:dialog.t("应用路径");value:dialog.view.path}
                        Field {label:dialog.t("已核验发布者");value:dialog.view.publisher}
                        Field {label:dialog.t("原快捷方式");value:dialog.view.before}
                        Field {label:dialog.t("目标快捷方式");value:dialog.view.destination}
                        ColumnLayout {
                            spacing:6;Layout.fillWidth:true
                            visible:!!dialog.view.key&&!dialog.view.reason&&!dialog.view.review&&!dialog.view.saved
                            Caption {text:dialog.t("快捷方式备注（可选）")}
                            TextField {
                                id:note;objectName:"entryNote"
                                Layout.fillWidth:true;Layout.minimumWidth:80;implicitHeight:38
                                font.pixelSize:Math.round(13*appearance.fontScale)
                                enabled:!dialog.locked
                                leftPadding:12;rightPadding:12;maximumLength:24;selectByMouse:true
                                color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
                                placeholderText:dialog.t("例如 办公")
                                onTextEdited:dialog.service.edit(text)
                                background:Rectangle {
                                    radius:9;color:Qt.alpha(appearance.palette.overlay,.05)
                                    border.color:note.activeFocus?appearance.accentColor:appearance.palette.line
                                    Behavior on border.color {ColorAnimation{duration:Math.round(120*appearance.motionScale)}}
                                }
                            }
                        }
                        Field {label:"SHA-256";value:dialog.view.digest}
                        Caption {
                            visible:!!dialog.view.title
                            text:dialog.t("不添加参数，不改 Windows 启动状态。撤回时请在启动项列表中选择「禁用」。")
                        }
                    }
                }
            }
        }
        Caption {
            objectName:"entryStatus";text:dialog.t(dialog.view.message)
            color:dialog.view.warning?appearance.palette.warning:dialog.view.saved?appearance.primaryForeground:appearance.palette.text
        }
        RowLayout {
            Layout.fillWidth:true;spacing:9
            ButtonItem {
                objectName:"entryWindows";text:"Windows 启动应用";iconName:"external";quiet:true
                visible:!dialog.view.review&&!dialog.view.saved;onClicked:dialog.service.settings()
            }
            Item {Layout.fillWidth:true}
            ButtonItem {
                objectName:"entryPreview";visible:!dialog.view.review&&!dialog.view.saved
                text:"预览变更";primary:true
                enabled:!dialog.view.loading&&!!dialog.view.key&&!dialog.view.reason
                onClicked:dialog.service.preview()
            }
            ButtonItem {
                objectName:"entryCancel";visible:dialog.view.review;text:"取消"
                onClicked:dialog.service.confirm(false)
            }
            ButtonItem {
                objectName:"entryConfirm";visible:dialog.view.review
                text:dialog.view.edit?"确认更改备注":"确认创建启动项";primary:true
                onClicked:dialog.service.confirm(true)
            }
            ButtonItem {
                objectName:"entryFinish";visible:dialog.view.saved;text:"返回启动管理";primary:true
                onClicked:dialog.close()
            }
        }
    }
}
