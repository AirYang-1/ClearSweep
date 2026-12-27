import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id:dialog
    objectName:"verificationDialog"
    readonly property var r:backend.verificationReport
    readonly property bool warning:r.checksum==="mismatch"||r.checksum==="invalid"||
        ["invalid","unrecognized"].includes(r.signature)||["mismatch","untrusted"].includes(r.windows)
    readonly property var hash:({match:"一致",mismatch:"不一致",invalid:"清单格式无效",development:"开发版",unavailable:"未核实"})
    readonly property var proof:({verified:"签名已核实",absent:"未提供",unavailable:"未能获取",invalid:"签名无效",
        unrecognized:"未知签名者",unchecked:"未核验"})
    readonly property var trust:({trusted:"本地信任通过",absent:"未检出",mismatch:"签名不符",untrusted:"不受本机信任",unknown:"未核实"})
    function label(text){return appearance.localized(text,appearance.language)}
    function signatureDetail(){
        switch(r.signature){
        case "verified": return "校验清单与项目认可的签名证书匹配。"
        case "absent": return "此版本没有公开独立签名，无法确认清单签名者。"
        case "unavailable": return "无法读取签名附件，请稍后重试。"
        case "invalid": return "签名文件无效或与本次下载的清单不符。"
        case "unrecognized": return "清单有签名，但签名证书未列入项目认可名单。"
        default:return "没有可核对的官方清单，跳过独立签名检查。"
        }
    }
    function trustDetail(){
        switch(r.windows){
        case "trusted":return r.publisher||label("签名通过本地信任校验")
        case "absent":return label("未检测到可校验的内嵌签名")
        case "mismatch":return label("签名与文件内容不符")
        default:return label("签名无法通过本地信任校验")
        }
    }
    modal:true;focus:true;parent:Overlay.overlay;anchors.centerIn:parent
    width:Math.min(720,parent.width-48)
    height:Math.min(parent.height-42,Math.max(410,(contentsLoader.item?.preferredHeight||415)+2*padding))
    padding:22
    closePolicy:Popup.CloseOnEscape
    onAboutToShow:copied.stop()
    Timer {id:copied;interval:1600}
    Overlay.modal:Rectangle {color:"#99060609";radius:18}
    component Caption:Text {
        Layout.fillWidth:true;Layout.minimumWidth:0;textFormat:Text.PlainText
        font.pixelSize:Math.round(13*appearance.fontScale)
        color:appearance.palette.muted;wrapMode:Text.Wrap
    }
    component CheckRow:GlassPanel {
        id:card
        required property string title
        required property string stateText
        required property string detail
        required property string prefix
        property string idText:""
        property bool good:false
        property bool caution:false
        Layout.fillWidth:true;implicitHeight:contents.implicitHeight+27
        ColumnLayout {
            id:contents;anchors.fill:parent;anchors.margins:13;spacing:6
            RowLayout {
                Layout.fillWidth:true;spacing:12
                Caption {text:card.title;color:appearance.palette.text;font.weight:Font.DemiBold}
                Rectangle {
                    implicitHeight:7; implicitWidth:7;radius:4
                    color:stateLabel.color
                }
                Text {
                    id:stateLabel;objectName:card.prefix+"State"
                    font.pixelSize:Math.round(13*appearance.fontScale);font.weight:Font.DemiBold
                    text:card.stateText;textFormat:Text.PlainText
                    color:card.good?appearance.palette.success:card.caution?appearance.palette.warning:appearance.palette.muted
                }
            }
            Caption {objectName:card.prefix+"Detail";text:card.detail}
            Caption {
                objectName:card.prefix+"Digest";visible:!!text;text:card.idText;wrapMode:Text.WrapAnywhere
                font.family:"Consolas";font.pixelSize:Math.round(12*appearance.fontScale)
            }
        }
    }
    contentItem:Loader {
        id:contentsLoader
        active:dialog.visible && !!dialog.r.digest
        sourceComponent:ColumnLayout {
            spacing:12
            readonly property real preferredHeight:heading.implicitHeight+name.implicitHeight+checks.implicitHeight+
                footer.implicitHeight+buttons.implicitHeight+4*spacing+5
            RowLayout {
                id:heading
                Layout.fillWidth:true;spacing:12
                Caption {
                    text:dialog.label("官方文件校验");font.weight:Font.DemiBold
                    color:appearance.palette.text;font.pixelSize:Math.round(19*appearance.fontScale)
                }
                Caption {
                    objectName:"checkedTime";Layout.fillWidth:false
                    visible:!!dialog.r.checkedAt
                    text:dialog.label("上次校验")+"  "+(dialog.r.checkedAt||"")
                }
            }
            Caption {
                id:name
                objectName:"checkedFilename";text:(dialog.r.path||dialog.r.filename)+(dialog.r.version?"  ·  v"+dialog.r.version:"")
                maximumLineCount:1;elide:Text.ElideMiddle
                HoverHandler {id:fileHover}
                DarkTip {visible:fileHover.hovered&&parent.truncated;text:parent.text}
            }
            ScrollView {
                id:body;Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                ColumnLayout {
                    id:checks
                    width:body.availableWidth-10;spacing:9
                    CheckRow {
                        prefix:"hash";title:dialog.label("官方 SHA-256")
                        stateText:dialog.label(dialog.hash[dialog.r.checksum]||"未核实")
                        good:dialog.r.checksum==="match";caution:["mismatch","invalid"].includes(dialog.r.checksum)
                        detail:appearance.localizedStatus(dialog.r.message||"",appearance.language)
                        idText:dialog.r.digest+(dialog.r.checksum==="mismatch"?"\n"+dialog.label("预期值")+"  "+dialog.r.expected:"")
                    }
                    CheckRow {
                        prefix:"release";title:dialog.label("独立发布签名")
                        stateText:dialog.label(dialog.proof[dialog.r.signature]||"未核实")
                        good:dialog.r.signature==="verified";caution:["invalid","unrecognized"].includes(dialog.r.signature)
                        detail:dialog.label(dialog.signatureDetail())
                        idText:dialog.r.signerId?dialog.label("证书指纹")+"\n"+dialog.r.signerId:""
                    }
                    CheckRow {
                        prefix:"windows";title:dialog.label("Windows 发布者")+" · Authenticode"
                        stateText:dialog.label(dialog.trust[dialog.r.windows]||"未核实")
                        good:dialog.r.windows==="trusted";caution:["mismatch","untrusted"].includes(dialog.r.windows)
                        detail:dialog.trustDetail()
                        idText:dialog.r.publisherId?dialog.label("证书指纹")+"\n"+dialog.r.publisherId:""
                    }
                }
            }
            Caption {
                id:footer
                text:dialog.label(dialog.warning?"请暂缓运行此文件，核对下载来源和签名。":
                    "哈希仅比较文件内容。Windows 校验使用本机信任信息，不能代替项目签名。")
                color:dialog.warning?appearance.palette.warning:appearance.palette.muted
            }
            RowLayout {
                id:buttons
                Layout.fillWidth:true
                GlassButton {
                    objectName:"copyCheckedDigest";text:copied.running?"已复制":"复制 SHA-256"
                    iconName:copied.running?"check":"copy";quiet:true;implicitHeight:35
                    onClicked:if(backend.copyDownloadDigest())copied.restart()
                }
                Item {Layout.fillWidth:true}
                GlassButton {
                    objectName:"verifyAnother";text:"重新选择…";implicitHeight:35
                    onClicked:{dialog.close();backend.verifyDownload()}
                }
                GlassButton {objectName:"closeVerification";text:"关闭";primary:true;implicitHeight:35;onClicked:dialog.close()}
            }
        }
    }
}
