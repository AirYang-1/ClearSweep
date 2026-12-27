import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dialog
    objectName: "diagnosticsDialog"
    readonly property var report: backend.diagnostics
    function label(text) { return appearance.localized(text,appearance.language) }
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true; focus: true
    closePolicy: Popup.CloseOnEscape
    width: Math.min(846, parent.width-36)
    height: Math.min(622, parent.height-36)
    padding: 20
    onAboutToShow: report.begin()
    onClosed: report.close()
    Overlay.modal: Rectangle { color:"#99060609"; radius:18 }

    contentItem: Loader {
        active: dialog.visible
        sourceComponent: ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                LineIcon { name:"file"; width:23; height:23; ink:appearance.primaryForeground }
                Text {
                    Layout.fillWidth:true; wrapMode:Text.Wrap
                    font.pixelSize:Math.round(18*appearance.fontScale); font.weight:Font.DemiBold
                    color:appearance.palette.text; text:dialog.label("本机诊断报告")
                }
                GlassButton {
                    objectName:"refreshReport"; iconName:"refresh"
                    quiet:true; text:"刷新"; implicitHeight:36
                    enabled:!dialog.report.loading && dialog.report.selected.length>0
                    onClicked:dialog.report.refresh()
                }
            }
            Text {
                Layout.fillWidth:true; wrapMode:Text.Wrap
                font.pixelSize:Math.round(12*appearance.fontScale); color:appearance.palette.muted
                text:dialog.label("只读取选中项。报告不含账户、路径、软件名或设备标识，不会自动上传。")
            }
            RowLayout {
                Layout.fillWidth:true; Layout.fillHeight:true; spacing:12
                ColumnLayout {
                    Layout.alignment:Qt.AlignTop
                    Layout.preferredWidth:Math.round(192*appearance.fontScale)
                    Layout.maximumWidth:Layout.preferredWidth
                    spacing:6
                    Repeater {
                        model:[["system","系统与版本","apps"],["timing","启动耗时","clock"],["hardware","硬件摘要","chip"],
                            ["storage","磁盘与卷","disk"],["history","操作统计","layers"]]
                        delegate: GlassButton {
                            required property var modelData
                            objectName:"reportSection-"+modelData[0]
                            text:modelData[1]; iconName:selected ? "check" : modelData[2]
                            selected:dialog.report.selected.includes(modelData[0])
                            Accessible.checkable:true; Accessible.checked:selected
                            Layout.fillWidth:true; alignLeft:true; quiet:true; selectionRail:true
                            onClicked:dialog.report.toggle(modelData[0])
                        }
                    }
                    Text {
                        Layout.fillWidth:true; Layout.topMargin:6; wrapMode:Text.Wrap
                        font.pixelSize:Math.round(12*appearance.fontScale); color:appearance.palette.muted
                        text:dialog.label("取消勾选会停止读取并移除对应内容。")
                    }
                }
                GlassPanel {
                    objectName:"reportPreviewPanel"
                    Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumWidth:260
                    Layout.preferredWidth:560; radius:12
                    ScrollView {
                        id: scroll
                        objectName:"reportScroll"
                        anchors.fill:parent; anchors.margins:10; clip:true
                        contentWidth:availableWidth; ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                        ScrollBar.vertical: ScrollBar {
                            id:previewBar
                            objectName:"previewScrollBar"
                            parent:scroll
                            x:scroll.width-width; y:0; width:6; height:scroll.height
                            padding:0; z:2
                            policy: size < 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                            contentItem: Rectangle {
                                radius:3; implicitWidth:5; implicitHeight:32
                                color:Qt.alpha(appearance.palette.muted, previewBar.pressed ? .9 : .5)
                            }
                        }
                        TextArea {
                            objectName:"diagnosticPreview"
                            readOnly:true; textFormat:TextEdit.PlainText
                            selectByMouse:true; wrapMode:TextEdit.Wrap
                            color:appearance.palette.text; selectedTextColor:appearance.palette.text
                            selectionColor:Qt.alpha(appearance.accentColor,.35)
                            placeholderTextColor:appearance.palette.muted
                            font.pixelSize:Math.round(13*appearance.fontScale)
                            placeholderText:dialog.label("请至少选择一项。")
                            text:dialog.report.preview
                            rightPadding:12
                            background:null
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth:true; spacing:10
                Text {
                    Layout.fillWidth:true; Layout.minimumWidth:0; wrapMode:Text.Wrap
                    objectName:"diagnosticNotice"
                    text:dialog.label(dialog.report.loading ? "正在读取…" : dialog.report.notice || "仅保存预览中的文字。")
                    font.pixelSize:Math.round(12*appearance.fontScale)
                    color:dialog.report.notice && dialog.report.notice!=="诊断报告已保存。" ? appearance.palette.warning : appearance.palette.muted
                }
                GlassButton {objectName:"closeReport";text:"关闭";quiet:true;onClicked:dialog.close()}
                GlassButton {
                    objectName:"saveReport";text:"保存 TXT…";primary:true;iconName:"export"
                    enabled:dialog.report.ready && !backend.picker.active
                    onClicked:dialog.report.save()
                }
            }
        }
    }
}
