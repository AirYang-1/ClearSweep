import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dialog
    objectName:"scanExplanation"
    property var facts: ({})
    property var request: ({})
    property string response:""
    property string problem:""
    property bool waiting:false
    property bool raw:false
    readonly property bool reviewing:!!request.preview
    readonly property bool answered:response.length>0
    function label(value) { return appearance.localized(value || "",appearance.language) }
    function edit() {
        backend.cancelAssistantPreview()
        raw=false
        request = ({})
        response = ""
        problem = ""
    }
    function nextStep() {
        if (waiting || backend.busy) return
        if (answered) { edit(); return }
        if (reviewing) {
            waiting=true
            raw=false
            const reason=backend.sendAssistant()
            request=({})
            if (reason) { waiting=false; problem=reason }
            return
        }
        const result=backend.previewAssistant(modelField.text,question.text)
        problem=result.error||""
        if (!problem) request=result
    }
    parent:Overlay.overlay;anchors.centerIn:parent
    width:Math.min(718,parent.width-36)
    height:Math.min(582,parent.height-36)
    modal:true;focus:true;padding:20
    closePolicy:Popup.CloseOnEscape
    Overlay.modal:Rectangle {color:"#99060609";radius:18}
    onAboutToHide:backend.dismissExplanation()
    onClosed:{
        facts=({});request=({});response="";problem="";waiting=false;raw=false
        question.clear()
    }
    Connections {
        target:backend
        function onExplanation(value) {
            dialog.facts=value
            dialog.request=({})
            dialog.response=""
            dialog.problem=""
            dialog.waiting=false
            question.clear()
            dialog.open()
        }
        function onAssistantReply(message,failed) {
            if (!dialog.visible || !dialog.waiting) return
            dialog.waiting=false
            if (failed) dialog.problem=message
            else dialog.response=message
        }
    }
    component Caption: Text {
        Layout.fillWidth:true; Layout.minimumWidth:0; textFormat:Text.PlainText
        font.pixelSize:Math.round(12*appearance.fontScale)
        color:appearance.palette.muted;wrapMode:Text.Wrap
    }
    component Entry: TextField {
        Layout.fillWidth:true; Layout.minimumWidth:0;implicitHeight:40
        leftPadding:12; rightPadding:12;selectByMouse:true
        color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
        Accessible.name:placeholderText
        background:Rectangle {
            radius:9;color:Qt.alpha(appearance.palette.overlay,.085)
            border.color:parent.activeFocus ? appearance.primaryForeground : Qt.alpha(appearance.palette.overlay,.16)
        }
        onTextEdited: dialog.problem=""
    }
    contentItem:ColumnLayout {
        spacing:12
        RowLayout {
            Layout.fillWidth:true; spacing:10
            LineIcon {name:"info";width:23;height:23;ink:appearance.primaryForeground}
            Caption {
                text:dialog.label(dialog.reviewing?"核对提交内容":dialog.answered?"模型答复":"结果说明")
                font.pixelSize:Math.round(19*appearance.fontScale);font.weight:Font.DemiBold;color:appearance.palette.text
            }
            Caption {
                Layout.fillWidth:false; color:appearance.primaryForeground
                text:dialog.reviewing ? dialog.request.endpoint : dialog.facts.title||""
            }
        }
        Caption {
            objectName:"explanationScope"
            text:dialog.reviewing ? dialog.label("先只发送模型名。确认是本机模型后，才提交下方摘要和你的问题原文。") :
                 dialog.answered ? dialog.label("回答仅供参考，不能改变扫描结果或执行操作。") :
                 dialog.waiting ? dialog.label("请求已提交。关闭窗口会忽略后续答复。") :
                 dialog.label("本机说明无需模型。下方原始路径和诊断不会自动加入问题。")
        }
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true;radius:12
            ScrollView {
                visible:!dialog.answered && !dialog.raw
                id:factScroll
                anchors.fill:parent;anchors.margins:16;clip:true
                contentWidth:availableWidth;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                onVisibleChanged: if (contentItem) contentItem.contentY=0
                ColumnLayout {
                    width:factScroll.availableWidth-8;spacing:12
                    Repeater {
                        model:dialog.reviewing ?
                            [["提交模型","PreviewModel",dialog.request.model],["扫描摘要","Summary",dialog.request.summary],
                             ["你的问题","PreviewQuestion",dialog.request.question],["对模型的要求","Instruction",dialog.request.instruction]] :
                            [["位置","Path",dialog.facts.path],["证据详情","Evidence",dialog.facts.evidence],
                             ["操作限制","Action",dialog.facts.action],["风险与核对建议","Advice",dialog.facts.advice]]
                        onModelChanged:if(factScroll.contentItem)factScroll.contentItem.contentY=0
                        delegate:ColumnLayout {
                            required property var modelData
                            Layout.fillWidth:true;spacing:4
                            Caption {
                                text:dialog.label(modelData[0]);font.weight:Font.DemiBold
                                color:modelData[1]==="Action"?appearance.palette.warning:appearance.primaryForeground
                            }
                            TextArea {
                                Layout.fillWidth:true;Layout.minimumWidth:0
                                objectName:"explanation"+modelData[1]
                                text:modelData[2]||""; textFormat:TextEdit.PlainText
                                readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap
                                font.pixelSize:Math.round(13*appearance.fontScale)
                                padding:0;color:appearance.palette.text;background:Item {}
                            }
                        }
                    }
                }
            }
            ScrollView {
                id:scroller;anchors.fill:parent;anchors.margins:14;clip:true
                visible:dialog.answered||dialog.raw
                contentWidth:availableWidth;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                TextArea {
                    id:description;objectName:"explanationText"
                    textFormat:TextEdit.PlainText;readOnly:true;selectByMouse:true;wrapMode:TextEdit.Wrap
                    color:appearance.palette.text
                    font.pixelSize:Math.round((dialog.reviewing?12:13)*appearance.fontScale)
                    text:dialog.answered ? dialog.response : dialog.request.preview||""
                    background:Item {}
                    onTextChanged:{
                        cursorPosition=0
                        if(scroller.contentItem)scroller.contentItem.contentY=0
                    }
                }
            }
        }
        Caption {
            visible:!!dialog.problem; objectName:"assistantProblem"
            text:dialog.problem;color:appearance.palette.warning
        }
        ColumnLayout {
            visible:!dialog.reviewing&&!dialog.answered&&!dialog.waiting
            Layout.fillWidth:true; spacing:8
            Caption {text:dialog.label("可选 · 询问本机 Ollama");color:appearance.primaryForeground}
            RowLayout {
                Layout.fillWidth:true;spacing:8
                Entry {
                    id:modelField;objectName:"explanationModel";maximumLength:96
                    Layout.preferredWidth:234;Layout.maximumWidth:dialog.width*.38
                    placeholderText:dialog.label("已安装的 Ollama 模型名称")
                }
                Entry {
                    id:question;objectName:"explanationQuestion";maximumLength:600
                    Layout.preferredWidth:390
                    placeholderText:dialog.label("例如：这个项目删了会有什么影响？")
                }
            }
        }
        RowLayout {
            Layout.fillWidth:true;spacing:9
            GlassButton {
                objectName:"explanationBack";visible:dialog.reviewing
                text:"返回修改"; quiet:true;onClicked:dialog.edit()
            }
            GlassButton {
                objectName:"explanationRaw";visible:dialog.reviewing
                text:dialog.raw?"易读预览":"原始请求";quiet:true;onClicked:dialog.raw=!dialog.raw
            }
            Item { Layout.fillWidth:true }
            GlassButton {objectName:"closeExplanation";text:"关闭";quiet:true;onClicked:dialog.close()}
            GlassButton {
                objectName:"explanationNext";primary:true
                text:dialog.waiting?"等待回复…":dialog.reviewing?"确认提交":dialog.answered?"继续提问":"预览提交内容"
                enabled:!backend.busy&&!dialog.waiting&&(dialog.answered||dialog.reviewing||
                         (!!modelField.text.trim()&&!!question.text.trim()))
                onClicked:dialog.nextStep()
            }
        }
    }
}
