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
    property bool external:false
    property bool configuring:false
    property bool removing:false
    property var profile: ({})
    readonly property bool reviewing:!!request.preview
    readonly property bool answered:response.length>0
    readonly property bool editing:!reviewing&&!answered&&!waiting&&!configuring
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
        if (configuring) {
            const info=removing ? backend.removeModelService() :
                backend.configureModelService(serviceUrl.text,serviceModel.text,serviceKey.text,remember.checked)
            profile=info
            problem=label(info.error)
            if (!problem) {
                serviceKey.clear()
                remember.checked=false
                if(removing) loadFields()
                else configuring=false
                removing=false
            }
            return
        }
        if (answered) { edit(); return }
        if (reviewing) {
            waiting=true
            raw=false
            const reason=backend.sendAssistant()
            request=({})
            if (reason) { waiting=false; problem=reason }
            return
        }
        const result=external ? backend.previewModelService(question.text) :
                               backend.previewAssistant(modelField.text,question.text)
        problem=result.error||""
        if (!problem) request=result
    }
    function loadFields() {
        serviceUrl.text=profile.endpoint||""
        serviceModel.text=profile.model||""
        serviceKey.clear()
        remember.checked=false
        removing=false
        configuring=true
    }
    function loadProfile() {
        profile=backend.loadModelService()
        problem=label(profile.error)
        if(!profile.ready) loadFields()
    }
    function switchService(remote) {
        if (external===remote) return
        edit()
        question.clear()
        external=remote
        if (remote&&!profile.ready) loadProfile()
    }
    function leaveSetup() {
        problem=""
        serviceKey.clear()
        remember.checked=false
        if (removing) { removing=false; return }
        configuring=false
        external=!!profile.ready
    }
    function resetService() {
        profile=({})
        external=false
        configuring=false
        removing=false
        serviceUrl.clear()
        serviceModel.clear()
        serviceKey.clear()
        remember.checked=false
    }
    parent:Overlay.overlay;anchors.centerIn:parent
    width:Math.min(752,parent.width-36)
    height:Math.min(620,parent.height-36)
    modal:true;focus:true;padding:20
    closePolicy:Popup.CloseOnEscape
    Overlay.modal:Rectangle {color:"#99060609";radius:18}
    onAboutToHide:{serviceKey.clear();backend.dismissExplanation()}
    onClosed:{
        facts=({});request=({});response="";problem="";waiting=false;raw=false
        question.clear()
        resetService()
    }
    Connections {
        target:backend
        function onExplanation(value) {
            dialog.resetService()
            dialog.raw=false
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
                text:dialog.label(dialog.configuring?"外部服务设置":dialog.reviewing?"核对提交内容":dialog.answered?"模型答复":"结果说明")
                font.pixelSize:Math.round(19*appearance.fontScale);font.weight:Font.DemiBold;color:appearance.palette.text
            }
            Caption {
                Layout.fillWidth:false; color:appearance.primaryForeground
                text:dialog.external ? dialog.label("外部 HTTPS") : dialog.reviewing ? dialog.request.endpoint : dialog.facts.title||""
            }
        }
        Caption {
            objectName:"explanationScope"
            color:dialog.external && dialog.reviewing ? appearance.palette.warning : appearance.palette.muted
            text:dialog.configuring ? dialog.label("填写兼容 Chat Completions 的服务。保存或预览不会联网。") :
                 dialog.reviewing && dialog.external ? dialog.label("将向下方外部服务发送摘要和你的问题原文。请确认目标与内容，服务方可能保存请求或收取费用。") :
                 dialog.reviewing ? dialog.label("先只发送模型名。确认是本机模型后，才提交下方摘要和你的问题原文。") :
                 dialog.answered ? dialog.label("回答仅供参考，不能改变扫描结果或执行操作。") :
                 dialog.waiting ? dialog.label("请求已提交。关闭窗口会忽略后续答复。") :
                 dialog.label("本机说明无需模型。下方原始路径和诊断不会自动加入问题。")
        }
        GlassPanel {
            visible:dialog.configuring
            Layout.fillWidth:true;Layout.fillHeight:true;radius:12
            ScrollView {
                id:setupScroll
                anchors.fill:parent;anchors.margins:17;clip:true
                contentWidth:availableWidth;ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                ColumnLayout {
                    width:setupScroll.availableWidth-9;spacing:10
                    Caption {
                        text:dialog.label(dialog.removing?"移除本机保存的服务与密钥？":"服务地址")
                        color:appearance.primaryForeground; font.weight:Font.DemiBold
                    }
                    Caption {
                        visible:dialog.removing; text:dialog.label("只删除 ClearSweep 保存的副本，服务商处的密钥仍然有效。")
                    }
                    Entry {
                        id:serviceUrl;objectName:"modelServiceUrl";maximumLength:301;visible:!dialog.removing
                        placeholderText:"https://api.example.com/v1"
                    }
                    Caption {
                        visible:!dialog.removing
                        text:dialog.label("可填写基础地址或完整的 /chat/completions 地址。仅支持公网 HTTPS 443。")
                    }
                    Caption { visible:!dialog.removing; text:dialog.label("模型标识");color:appearance.primaryForeground }
                    Entry {
                        id:serviceModel;objectName:"modelServiceName";maximumLength:129;visible:!dialog.removing
                        placeholderText:dialog.label("填写服务商提供的模型名称")
                    }
                    Caption { visible:!dialog.removing;text:dialog.label("API 密钥（可选）");color:appearance.primaryForeground }
                    Entry {
                        id:serviceKey;objectName:"modelServiceKey";maximumLength:515;visible:!dialog.removing
                        placeholderText:dialog.label("留空则不发送密钥，修改设置时请重新填写")
                        echoMode:TextInput.Password;passwordMaskDelay:0
                        inputMethodHints:Qt.ImhHiddenText|Qt.ImhSensitiveData|Qt.ImhNoPredictiveText
                    }
                    RowLayout {
                        visible:!dialog.removing;Layout.fillWidth:true
                        GlassCheckBox {
                            id:remember;objectName:"modelServiceRemember"
                            enabled:!!dialog.profile.writable;Accessible.name:saveNote.text
                        }
                        Caption {
                            id:saveNote
                            text:dialog.label(dialog.profile.stored?"替换此账户已保存的服务和密钥":"使用当前 Windows 账户保护并保存服务和密钥")
                            color:appearance.palette.text
                            TapHandler { enabled:remember.enabled;onTapped:remember.toggle() }
                        }
                    }
                    Caption {
                        visible:!dialog.removing
                        text:dialog.label("不勾选时只在本窗口使用。密钥不进入预览、报告或配置导出。")
                    }
                }
            }
        }
        GlassPanel {
            visible:!dialog.configuring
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
                        model:dialog.reviewing ? (dialog.external ?
                            [["目标服务","Endpoint",dialog.request.endpoint],["身份验证","Auth",dialog.label(dialog.request.hasKey?"随请求发送 Bearer 密钥":"不发送密钥")]] : [])
                            .concat([["提交模型","PreviewModel",dialog.request.model],["扫描摘要","Summary",dialog.request.summary],
                             ["你的问题","PreviewQuestion",dialog.request.question],["对模型的要求","Instruction",dialog.request.instruction]]) :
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
            visible:dialog.editing
            Layout.fillWidth:true; spacing:8
            GlassTabBar {
                objectName:"modelServiceTabs"
                GlassButton {
                    objectName:"modelServiceLocal"
                    text:"本机 Ollama";selected:!dialog.external;selectionRail:true;quiet:true
                    implicitHeight:34;sideInset:10;onClicked:dialog.switchService(false)
                }
                GlassButton {
                    objectName:"modelServiceExternal"
                    text:"外部 HTTPS";selected:dialog.external;selectionRail:true;quiet:true
                    implicitHeight:34;sideInset:10;onClicked:dialog.switchService(true)
                }
                Item { Layout.fillWidth:true }
                GlassButton {
                    objectName:"modelServiceEdit";text:"服务设置";iconName:"settings";quiet:true
                    visible:dialog.external;implicitHeight:34;sideInset:9
                    onClicked:{dialog.problem="";dialog.loadFields()}
                }
            }
            Caption {
                visible:dialog.external
                objectName:"modelServiceTarget"
                text:dialog.label(dialog.profile.saved?"已保存":"仅本次使用")+"  ·  "+(dialog.profile.model||"")+"  ·  "+(dialog.profile.endpoint||"")
                color:appearance.primaryForeground;maximumLineCount:2;elide:Text.ElideRight
                HoverHandler { id:targetHover }
                DarkTip { visible:targetHover.hovered&&parent.truncated;text:parent.text }
            }
            RowLayout {
                Layout.fillWidth:true;spacing:8
                Entry {
                    id:modelField;objectName:"explanationModel";maximumLength:96
                    visible:!dialog.external
                    Layout.preferredWidth:234;Layout.maximumWidth:dialog.width*.38
                    placeholderText:dialog.label("已安装的 Ollama 模型名称")
                }
                Entry {
                    id:question;objectName:"explanationQuestion";maximumLength:600
                    Layout.preferredWidth:390
                    placeholderText:dialog.label(dialog.external?"请勿填写真实路径、个人资料或密钥":"例如：这个项目删了会有什么影响？")
                }
            }
        }
        RowLayout {
            Layout.fillWidth:true;spacing:9
            GlassButton {
                objectName:"modelServiceBack";visible:dialog.configuring
                text:"返回";quiet:true;sideInset:10;onClicked:dialog.leaveSetup()
            }
            GlassButton {
                objectName:"modelServiceRemove";visible:dialog.configuring&&!dialog.removing&&!!dialog.profile.stored
                text:"移除已存服务";quiet:true;sideInset:10
                onClicked:{dialog.removing=true;dialog.problem="";serviceKey.clear();setupScroll.contentItem.contentY=0}
            }
            GlassButton {
                objectName:"modelServiceReload";visible:dialog.configuring&&!dialog.removing&&!!dialog.problem
                text:"重新读取";quiet:true;sideInset:10
                onClicked:{dialog.loadProfile();dialog.loadFields()}
            }
            GlassButton {
                objectName:"explanationBack";visible:dialog.reviewing
                text:"返回修改"; quiet:true;onClicked:dialog.edit()
            }
            GlassButton {
                objectName:"explanationRaw";visible:dialog.reviewing
                text:dialog.raw?"易读预览":"原始请求";quiet:true;onClicked:dialog.raw=!dialog.raw
            }
            Item { Layout.fillWidth:true }
            GlassButton {objectName:"closeExplanation";text:"关闭";quiet:true;sideInset:10;onClicked:dialog.close()}
            GlassButton {
                objectName:"explanationNext";primary:true
                text:dialog.configuring ? (dialog.removing?"确认移除":remember.checked?"保存并使用":"仅本次使用") :
                     dialog.waiting?"等待回复…":dialog.reviewing?(dialog.external?"发送至外部服务":"确认提交"):dialog.answered?"继续提问":"预览提交内容"
                enabled:!backend.busy&&!dialog.waiting&&(dialog.configuring ?
                        dialog.removing||!!serviceUrl.text.trim()&&!!serviceModel.text.trim() :
                        dialog.answered||dialog.reviewing||((dialog.external?!!dialog.profile.ready:!!modelField.text.trim())&&!!question.text.trim()))
                onClicked:dialog.nextStep()
            }
        }
    }
}
