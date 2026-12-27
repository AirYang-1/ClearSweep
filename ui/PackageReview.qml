import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dlg
    objectName:"packageReview"
    parent:Overlay.overlay
    anchors.centerIn:parent
    width:Math.min(754,parent.width-44)
    height:Math.min(630,parent.height-46)
    modal:true;focus:true;padding:22
    readonly property var service:backend.sources.packages
    readonly property var stateInfo: service.info
    readonly property bool working:stateInfo.busy
    readonly property bool confirm:stateInfo.mode==="confirm"
    readonly property bool verified:stateInfo.mode==="verified"||stateInfo.mode==="sent"
    readonly property bool recovery:stateInfo.mode==="error"||stateInfo.mode==="paused"
    closePolicy:working?Popup.NoAutoClose:Popup.CloseOnEscape
    Overlay.modal:Rectangle {color:"#99060609";radius:18}
    function tr(key) {return appearance.localized(key||"",appearance.language)}
    function megabytes(n) {return (n/1048576).toFixed(2)+" MiB"}
    function pause() { if(!working) close() }
    onAboutToHide:service.pause()
    Connections {
        target:dlg.service
        function onPresented(){dlg.open()}
        function onChanged(){if(!dlg.service.active&&dlg.visible)dlg.close()}
    }
    component Note: Text {
        Layout.fillWidth:true;Layout.minimumWidth:0
        color:appearance.palette.muted;textFormat:Text.PlainText;wrapMode:Text.Wrap
        font.pixelSize:Math.round(13*appearance.fontScale)
    }
    component Action: GlassButton {
        implicitHeight:36;sideInset:12;enabled:!dlg.working
    }
    component Fact: RowLayout {
        property string title
        property string value
        property bool compact:/^[a-f0-9]{64}$/.test(value)
        visible:!!value;spacing:12
        Layout.fillWidth:true
        Note {
            Layout.fillWidth:false;Layout.preferredWidth:Math.round(140*appearance.fontScale)
            Layout.alignment:Qt.AlignTop;text:parent.title
        }
        TextEdit {
            Layout.fillWidth:true;Layout.minimumWidth:0
            text:parent.value;readOnly:true;selectByMouse:true
            color:appearance.palette.text;textFormat:TextEdit.PlainText;wrapMode:TextEdit.WrapAnywhere
            selectionColor:Qt.alpha(appearance.accentColor,.35);selectedTextColor:appearance.palette.text
            font.family:parent.compact?"Consolas":"Microsoft YaHei UI"
            font.pixelSize:parent.compact?Math.min(13,Math.round(12*appearance.fontScale)):Math.round(13*appearance.fontScale)
        }
    }

    contentItem:ColumnLayout {
        spacing:13
        RowLayout {
            Layout.fillWidth:true;spacing:12
            LineIcon {
                implicitWidth:26;implicitHeight:26;ink:appearance.primaryForeground
                name:dlg.verified?"check":dlg.stateInfo.batch?"layers":"download"
            }
            ColumnLayout {
                Layout.fillWidth:true;spacing:3
                Note {
                    text:dlg.tr(dlg.confirm?"确认打开安装程序":dlg.stateInfo.batch?"分批装机":"核对安装包")
                    color:appearance.primaryForeground;font.weight:Font.Medium
                }
                Note {
                    text:dlg.stateInfo.title||""
                    font.pixelSize:Math.round(21*appearance.fontScale);font.weight:Font.DemiBold
                    color:appearance.palette.text
                }
            }
            Action {
                objectName:"packagePause"
                visible:!dlg.working&&!dlg.confirm
                text:dlg.stateInfo.batch?"暂停并返回":"关闭"
                quiet:true;onClicked:dlg.pause()
            }
        }
        RowLayout {
            visible:dlg.stateInfo.batch&&!dlg.confirm;spacing:10
            Action {
                objectName:"packagePrevious";iconName:"previous";text:"上一项";quiet:true
                enabled:!dlg.working&&dlg.stateInfo.position>0
                onClicked:dlg.service.move(-1)
            }
            Note {
                horizontalAlignment:Text.AlignHCenter
                text:(dlg.stateInfo.position+1)+"  /  "+dlg.stateInfo.total+"   ·   "+dlg.tr("逐项确认")
            }
            Action {
                objectName:"packageNext";iconName:"next";text:"下一项";quiet:true
                enabled:!dlg.working&&dlg.stateInfo.position+1<dlg.stateInfo.total
                onClicked:dlg.service.move(1)
            }
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:70
            Flickable {
                id:scroll
                anchors.fill:parent;anchors.margins:15;clip:true
                contentWidth:width;contentHeight:facts.implicitHeight
                ScrollBar.vertical:ScrollBar {width:5}
                Connections {
                    target:dlg.service
                    function onPresented(){scroll.contentY=0}
                }
                property string cursor:dlg.stateInfo.key+dlg.stateInfo.mode
                onCursorChanged:contentY=0
                ColumnLayout {
                    id:facts;width:Math.max(0,scroll.width-10);spacing:8
                    Fact {title:dlg.tr("官网");value:dlg.stateInfo.host||""}
                    Fact {title:dlg.tr("发布仓库");value:dlg.stateInfo.repo?"GitHub  ·  "+dlg.stateInfo.repo:""}
                    Fact {
                        title:dlg.tr("适用系统")
                        value:dlg.stateInfo.repo?"Windows 10 (2004+) / 11   ·   x64":""
                    }
                    Fact {
                        title:dlg.tr(dlg.stateInfo.fingerprint?"已核验发布者":"预期发布者")
                        value:dlg.stateInfo.publisher||""
                    }
                    Fact {
                        title:dlg.tr("安装范围");value:dlg.stateInfo.key==="powertoys"?dlg.tr("当前用户"):""
                    }
                    Rectangle {visible:!!dlg.stateInfo.name;Layout.fillWidth:true;height:1;color:appearance.palette.line}
                    Fact {
                        title:dlg.tr("版本与大小")
                        value:dlg.stateInfo.name?dlg.stateInfo.version+"  ·  "+dlg.megabytes(dlg.stateInfo.size):""
                    }
                    Fact {title:dlg.tr("保存位置");value:dlg.stateInfo.location||""}
                    Fact {title:"SHA-256";value:dlg.stateInfo.digest||""}
                    Fact {title:dlg.tr("证书指纹");value:dlg.stateInfo.fingerprint||""}
                    Fact {title:dlg.tr("下载地址");value:dlg.stateInfo.url||""}
                    Note {
                        visible:!dlg.stateInfo.name&&dlg.stateInfo.supported
                        text:dlg.tr("下载前可核对目标文件和保存位置。签名、发布者或摘要不符时不会交付安装包。")
                    }
                    Note {
                        visible:dlg.stateInfo.batch
                        text:dlg.tr("暂停后本窗口保留清单位置。停止下载会丢弃未完成部分，已核验的文件可复用。")
                    }
                }
            }
        }
        RowLayout {
            visible:dlg.working;spacing:10
            Note {text:dlg.tr(dlg.stateInfo.stage);color:appearance.primaryForeground}
            Note {
                visible:dlg.working&&dlg.stateInfo.size>0&&dlg.stateInfo.count>0;Layout.fillWidth:false
                text:dlg.megabytes(dlg.stateInfo.count)+" / "+dlg.megabytes(dlg.stateInfo.size)
            }
            Action {
                visible:dlg.stateInfo.interruptible;objectName:"packageStop"
                text:"停止";enabled:!dlg.stateInfo.stopping;onClicked:dlg.service.stop()
            }
        }
        Rectangle {
            visible:dlg.working&&dlg.stateInfo.size>0&&dlg.stateInfo.count>0
            Layout.fillWidth:true;implicitHeight:5;radius:3;color:appearance.palette.line
            Rectangle {
                height:parent.height;radius:height/2;color:appearance.primaryForeground
                width:parent.width*Math.min(1,dlg.stateInfo.count/Math.max(1,dlg.stateInfo.size))
                Behavior on width {NumberAnimation {duration:Math.round(85*appearance.motionScale)}}
            }
        }
        Note {
            objectName:"packageFeedback"
            visible:!dlg.working&&!!text;text:dlg.tr(dlg.stateInfo.message)
            color:dlg.stateInfo.warning||dlg.confirm?appearance.palette.warning:dlg.verified?appearance.primaryForeground:appearance.palette.text
        }
        Flow {
            visible:!dlg.working;Layout.fillWidth:true;Layout.preferredHeight:implicitHeight;spacing:8
            Action {
                objectName:"packageCheck";visible:!dlg.confirm&&dlg.stateInfo.supported
                text:dlg.stateInfo.mode==="idle"?"查询官方发布":"重新核对"
                iconName:"refresh";primary:!dlg.verified&&dlg.stateInfo.mode!=="preview"
                onClicked:dlg.service.check()
            }
            Action {
                objectName:"packageDownload";visible:dlg.stateInfo.mode==="preview"
                text:"确认下载";primary:true;iconName:"download";onClicked:dlg.service.download()
            }
            Action {
                objectName:"packagePrepare";visible:dlg.stateInfo.mode==="verified"
                text:"打开安装程序";primary:true;iconName:"external";onClicked:dlg.service.askOpen()
            }
            Action {
                objectName:"packageFolder"
                visible:!!dlg.stateInfo.name&&(dlg.verified||dlg.recovery)
                text:"打开目录";iconName:"folder";onClicked:dlg.service.folder()
            }
            Action {
                objectName:"packageWebsite";visible:!dlg.confirm
                text:"打开官网";quiet:dlg.stateInfo.supported;primary:!dlg.stateInfo.supported
                onClicked:dlg.service.website()
            }
            Action {
                objectName:"packageNo";visible:dlg.confirm
                text:"取消";onClicked:dlg.service.acceptOpen(false)
            }
            Action {
                objectName:"packageYes";visible:dlg.confirm
                text:"确认打开";primary:true;onClicked:dlg.service.acceptOpen(true)
            }
        }
    }
}
