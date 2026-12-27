import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dialog
    objectName: "vendorGuides"
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(866, parent.width-36)
    height: Math.min(586, parent.height-36)
    modal: true; focus: true; padding: 20
    closePolicy: Popup.CloseOnEscape
    Overlay.modal: Rectangle { color:"#99060609"; radius:18 }
    property var info: ({})
    function label(value) { return appearance.localized(value || "", appearance.language) }
    function present(origin) {
        info = backend.vendorGuides(origin)
        open()
    }
    onClosed: info = ({})

    component Note: Text {
        Layout.fillWidth:true; textFormat: Text.PlainText; wrapMode: Text.Wrap
        color:appearance.palette.muted; font.pixelSize:Math.round(12*appearance.fontScale)
    }
    contentItem: Loader {
        active: dialog.visible
        sourceComponent: ColumnLayout {
            id: body
            spacing:12
            readonly property string query: search.text.trim().toLowerCase()
            readonly property var rows: (dialog.info.guides||[]).filter(g=>
                !query || [g.product,dialog.label(g.tool),g.host].join(" ").toLowerCase().includes(query))
            readonly property int currentIndex: Math.max(0,rows.findIndex(g=>g.id===chosen))
            readonly property var current: rows[currentIndex] || ({})
            property string chosen: ""
            property bool failed: false
            onCurrentChanged: {
                failed=false
                if (details && details.contentItem) details.contentItem.contentY=0
            }
            RowLayout {
                Layout.fillWidth:true; spacing:12
                LineIcon {name:"external"; width:22; height:22; ink:appearance.primaryForeground}
                Note {
                    text:dialog.label("厂商工具"); color:appearance.palette.text
                    font.pixelSize:Math.round(19*appearance.fontScale);font.weight:Font.DemiBold
                }
                TextField {
                    id:search
                    objectName:"vendorSearch"
                    Layout.preferredWidth:Math.min(316,body.width*.50); implicitHeight:36
                    leftPadding:12;rightPadding:12; selectByMouse:true
                    color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
                    placeholderText:dialog.label("搜索产品、工具或官网域名")
                    Accessible.name:placeholderText
                    background:Rectangle {
                        radius:9; color:Qt.alpha(appearance.palette.overlay,.08)
                        border.color:search.activeFocus?appearance.primaryForeground:Qt.alpha(appearance.palette.overlay,.16)
                    }
                    onTextChanged:body.chosen=""
                }
            }
            Note {
                objectName:"vendorTarget"; visible:!!dialog.info.target
                text:(dialog.info.target||"") + (dialog.info.matched ? "" : "  ·  "+dialog.label("没有可靠匹配，请手动核对。"))
                maximumLineCount:2; elide:Text.ElideRight
                color:dialog.info.matched ? appearance.palette.text : appearance.palette.warning
                HoverHandler {id:targetHover}
                DarkTip {visible:targetHover.hovered&&parent.truncated;text:parent.text}
            }
            RowLayout {
                Layout.fillWidth:true;Layout.fillHeight:true;spacing:16
                ScrollView {
                    Layout.fillHeight:true;Layout.preferredWidth:Math.round(224*appearance.fontScale)
                    id:catalog;clip:true;contentWidth:availableWidth
                    ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                    Item {
                        width:catalog.availableWidth; implicitHeight:choices.implicitHeight
                        SelectionRail {
                            objectName:"vendorSelectionRail"; track:choices;markerOffset:-7
                            selectedItem:buttons.count ? buttons.itemAt(body.currentIndex) : null
                        }
                        Column {
                            id:choices; x:8; width:parent.width-11;spacing:4
                            Repeater {
                                id:buttons
                                model:body.rows
                                delegate:GlassButton {
                                    required property var modelData
                                    objectName:"vendor-"+modelData.id
                                    width:parent.width; implicitHeight:41; alignLeft:true
                                    text:modelData.product;translateLabel:false
                                    selected:modelData.id===body.current.id; quiet:true; selectionRail:true
                                    Accessible.checkable:true; Accessible.checked:selected
                                    onClicked:body.chosen=modelData.id
                                }
                            }
                        }
                    }
                }
                GlassPanel {
                    Layout.fillWidth:true; Layout.fillHeight:true; Layout.minimumWidth:250
                    Note {
                        visible:!body.current.id; text:dialog.label("没有符合条件的指南")
                        width:parent.width-34; anchors.centerIn:parent;horizontalAlignment:Text.AlignHCenter
                    }
                    ScrollView {
                        id:details;objectName:"vendorScroll"
                        visible:!!body.current.id
                        anchors.fill:parent;anchors.margins:17;clip:true;contentWidth:availableWidth
                        ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                        ColumnLayout {
                            width:details.availableWidth-8;spacing:11
                            Note {
                                objectName:"vendorStatus"
                                text:dialog.label(body.current.status || "手动查阅")
                                color:body.current.status==="产品与版本系列匹配" ? appearance.palette.success :
                                      body.current.status ? appearance.palette.warning : appearance.primaryForeground
                                font.weight:Font.DemiBold
                            }
                            Note {
                                text:dialog.label(body.current.tool)
                                font.weight:Font.DemiBold;font.pixelSize:Math.round(18*appearance.fontScale)
                                color:appearance.palette.text
                            }
                            Note { text:dialog.label(body.current.scope);color:appearance.palette.text }
                            Rectangle {
                                Layout.fillWidth:true;radius:9
                                color:Qt.alpha(appearance.palette.warning,.085)
                                implicitHeight:warning.implicitHeight+20
                                Note {
                                    id:warning; x:12;y:10;width:parent.width-24
                                    text:dialog.label(body.current.note);color:appearance.palette.warning
                                }
                            }
                            Note {
                                objectName:"vendorSource"
                                text:body.current.host||"";color:appearance.primaryForeground
                                HoverHandler { id:sourceHover }
                                DarkTip {visible:sourceHover.hovered;text:body.current.source||""}
                            }
                            Note {
                                text:(body.current.updated ? dialog.label("文档更新")+"  "+body.current.updated+"   ·   " : "")+
                                     dialog.label("链接核对")+"  "+(dialog.info.reviewed||"")
                            }
                            Note {
                                objectName:"vendorRelease";visible:body.current.id!=="docker"
                                text:body.current.published ?
                                    dialog.label("工具发布")+"  "+body.current.release+"  ·  "+body.current.published+" UTC" :
                                    dialog.label("工具发布日期未核实。")
                                HoverHandler { id:releaseHover }
                                DarkTip { visible:releaseHover.hovered&&!!body.current.releaseSource;text:body.current.releaseSource||"" }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth:true;spacing:10
                Note {
                    objectName:"vendorNotice"
                    color:body.failed?appearance.palette.warning:appearance.palette.muted
                    text:dialog.label(body.failed?"无法打开官网。请检查默认浏览器。":"仅打开官方说明页，不会下载或运行清除器。")
                }
                GlassButton {objectName:"closeGuides";text:"关闭";quiet:true;onClicked:dialog.close()}
                GlassButton {
                    objectName:"openGuide"; text:"查看官网说明";iconName:"external";primary:true
                    enabled:!!body.current.id && !backend.busy
                    onClicked:body.failed=!backend.openVendorGuide(body.current.id)
                }
            }
        }
    }
}
