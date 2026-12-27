import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "softwareSourcesPage"
    readonly property var service: backend.sources
    readonly property var packages: service.packages
    readonly property var info: service.info
    readonly property var answer: info.answer || ({})
    readonly property bool setup: service.mode==="setup"
    readonly property bool opener: service.mode==="opener"
    readonly property bool compact: width < 720*appearance.fontScale
    readonly property bool available: !backend.busy && !backend.uninstallQueue.running && !backend.picker.active
    property string group: "all"
    property string chosenKey: ""
    readonly property var rows: {
        const library=service.library
        if(setup) return service.plan.map(key => library.find(item=>item.key===key))
        if(opener) return info.matches.map(key => library.find(item=>item.key===key))
        const words=search.text.trim().toLowerCase().split(/\s+/).filter(Boolean)
        return library.filter(item=>{
            if(group!=="all" && item.group!==group) return false
            if(!words.length) return true
            const terms=[item.title,item.category,label(item.category),item.aliases,item.host,
                         item.summary,label(item.summary),item.extensions.join(" ")].join(" ").toLowerCase()
            return words.every(word=>terms.includes(word))
        })
    }
    readonly property int selectedIndex: rows.length ? Math.max(0,rows.findIndex(item=>item.key===chosenKey)) : -1
    readonly property var selected: selectedIndex<0 ? ({}) : rows[selectedIndex]
    readonly property bool added: !!selected.key && service.plan.includes(selected.key)
    function label(text) { return appearance.localized(text||"",appearance.language) }
    function focusSearch() {
        if (opener) ext.forceActiveFocus()
        else {
            if(setup) service.show("library")
            search.forceActiveFocus()
        }
    }
    function pick(index) {
        if(index<0 || index>=rows.length)return
        chosenKey=rows[index].key
        items.positionViewAtIndex(index,ListView.Contain)
        items.forceActiveFocus()
    }
    spacing: 9
    function keepVisible() {
        if (items.visible && selectedIndex>=0) items.positionViewAtIndex(selectedIndex,ListView.Contain)
    }
    onSelectedIndexChanged: Qt.callLater(keepVisible)
    onRowsChanged: Qt.callLater(keepVisible)
    Connections {
        target: page.service
        function onInputChanged(){ ext.text=page.service.currentExtension }
        function onResetSearch(){
            search.clear()
            page.group="all";page.chosenKey=""
            items.positionViewAtBeginning()
        }
    }
    component Copy: Text {
        Layout.fillWidth:true; Layout.minimumWidth:0
        font.pixelSize: Math.round(12*appearance.fontScale)
        color: appearance.palette.muted; wrapMode: Text.Wrap
        textFormat: Text.PlainText; lineHeight: 1.12
    }
    component Action: GlassButton {
        implicitHeight:35; sideInset:page.compact?9:13
        enabled: page.available
    }
    component Input: TextField {
        Layout.fillWidth:true;Layout.minimumWidth:60
        implicitHeight:36;leftPadding:12;rightPadding:36
        color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
        font.pixelSize: Math.round(13 * appearance.fontScale)
        selectionColor: Qt.alpha(appearance.accentColor,.32)
        selectedTextColor: appearance.palette.text
        background: Rectangle {
            radius: 10; color: Qt.alpha(appearance.palette.overlay,.043)
            border.color:parent.activeFocus?appearance.accentColor:appearance.palette.line
            Behavior on border.color { ColorAnimation {duration:Math.round(120*appearance.motionScale)} }
        }
    }
    RowLayout {
        Layout.fillWidth:true;spacing:6
        GlassTabBar {
            objectName: "sourceModes"
            Action {
                objectName: "sourceLibrary"; text:"软件库"; quiet:true;selectionRail:true
                selected:!page.opener&&!page.setup;onClicked:page.service.show("library")
            }
            Action {
                objectName:"sourceSetup"; text:page.label("装机清单")+(page.service.plan.length?" · "+page.service.plan.length:"")
                translateLabel:false;quiet:true;selected:page.setup;selectionRail:true
                onClicked:page.service.show("setup")
            }
            Action {
                objectName:"sourceOpener";text:"打开方式";quiet:true;selected:page.opener;selectionRail:true
                onClicked:page.service.show("opener")
            }
            Item { Layout.fillWidth:true }
        }
        Action {
            objectName:"importSetup";iconName:"file";text:page.compact?"":"导入清单"
            visible:page.setup&&!page.info.pending
            Accessible.name:page.label("导入清单"); onClicked:page.service.chooseList(false)
            DarkTip { visible:parent.hovered;text:parent.Accessible.name }
        }
        Action {
            objectName:"exportSetup";iconName:"export";text:page.compact?"":"导出清单"
            visible:page.setup&&!page.info.pending
            enabled:page.available&&page.service.plan.length>0
            Accessible.name:page.label("导出清单");onClicked:page.service.chooseList(true)
            DarkTip { visible:parent.hovered;text:parent.Accessible.name }
        }
    }
    RowLayout {
        Layout.fillWidth:true;spacing:8;visible:!page.opener&&!page.setup
        Input {
            id: search; objectName:"catalogSearch"; maximumLength:120
            placeholderText:page.label("搜索软件、用途、官网或扩展名")
            onTextChanged:page.chosenKey=""
            Keys.onDownPressed:page.pick(0)
            Action {
                anchors.verticalCenter:parent.verticalCenter;anchors.right:parent.right
                visible:!!search.text;width:34;implicitHeight:32;iconName:"close";quiet:true;sideInset:4
                Accessible.name:page.label("清空搜索");onClicked:{search.clear();search.forceActiveFocus()}
            }
        }
        Action {
            id:filter;objectName:"sourceFilter";iconName:"chevron"
            text:page.service.groups.find(g=>g.key===page.group)?.title||"全部"
            onClicked:menu.open()
            GlassPopup {
                id:menu;y:filter.height+4;x:filter.width-width
                width:Math.max(filter.width,Math.round(190*appearance.fontScale))
                implicitHeight:choices.implicitHeight+topPadding+bottomPadding
                contentItem:Column {
                    id:choices
                    Repeater {
                        model:page.service.groups
                        delegate:GlassMenuItem {
                            required property var modelData
                            objectName:"sourceGroup_"+modelData.key
                            width:choices.width;text:modelData.title;highlighted:modelData.key===page.group
                            onClicked:{menu.close();page.group=modelData.key;page.chosenKey=""}
                        }
                    }
                }
            }
        }
        Copy {Layout.fillWidth:false;text:page.label("显示 %1 项").replace("%1",page.rows.length)}
    }
    RowLayout {
        Layout.fillWidth:true; spacing:8;visible:page.opener
        Input {
            id:ext;objectName:"extensionQuery";maximumLength:34
            placeholderText:page.label("输入扩展名，如 .pdf")
            onTextEdited:page.service.editExtension(text)
            onAccepted:page.service.check(text)
        }
        Action {
            objectName:"pickExtension";text:"选择文件";iconName:page.compact?"":"file"
            onClicked:page.service.pickFile()
        }
        Action {
            objectName:"checkExtension";text:"查关联";iconName:page.compact?"":"search";primary:true
            enabled:page.available&&!!ext.text.trim()&&!page.info.busy
            onClicked:page.service.check(ext.text)
        }
        Action {
            objectName:"sourceDefaults";text:"默认应用";iconName:page.compact?"":"settings";quiet:true
            onClicked:page.service.defaults()
        }
    }
    Copy {
        objectName:"sourceFeedback"
        visible:!!text
        text:page.label(page.info.message || (page.setup&&!page.info.pending?"装机清单只在当前窗口保留。关闭前请导出清单。":""))
        color:page.info.warning?appearance.palette.warning:appearance.palette.muted
    }
    GlassPanel {
        visible:page.info.pending
        Layout.fillWidth:true;Layout.fillHeight:true
        ColumnLayout {
            anchors.fill:parent;anchors.margins:14;spacing:10
            Copy {
                text:page.label("预览装机清单");font.weight:Font.DemiBold
                font.pixelSize:Math.round(16*appearance.fontScale);color:appearance.palette.text
            }
            Copy {text:page.info.filename;wrapMode:Text.WrapAnywhere;maximumLineCount:3;elide:Text.ElideMiddle}
            ListView {
                Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                model:page.info.preview;spacing:4
                ScrollBar.vertical:ScrollBar{width:5}
                delegate:Rectangle {
                    required property var modelData
                    width:ListView.view.width-8;height:Math.round(36*appearance.fontScale)
                    radius:8;color:Qt.alpha(appearance.palette.overlay,.038)
                    RowLayout {
                        anchors.fill:parent;anchors.leftMargin:10;anchors.rightMargin:10
                        Copy {text:parent.parent.modelData.title;color:appearance.palette.text}
                        Copy {
                            Layout.fillWidth:false;text:page.label(parent.parent.modelData.added?"已在清单":"将要加入")
                            color:parent.parent.modelData.added?appearance.palette.muted:appearance.primaryForeground
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth:true
                Copy {text:page.label("新增 %1 项，保留原有顺序。").replace("%1",page.info.additions)}
                Action {objectName:"cancelSetup";text:"取消";onClicked:page.service.confirmList(false)}
                Action {
                    objectName:"confirmSetup";text:"合并清单";primary:true;enabled:page.available&&page.info.additions>0
                    onClicked:page.service.confirmList(true)
                }
            }
        }
    }
    GlassPanel {
        Layout.fillWidth:true;Layout.fillHeight:true;visible:page.opener&&!page.info.recommended
        ColumnLayout {
            anchors.fill:parent;anchors.margins:16;spacing:10
            Copy {
                text:page.label(page.answer.extension?"当前默认程序":"从本机文件关联开始") + (page.answer.extension?"   "+page.answer.extension:"")
                font.pixelSize:Math.round(16*appearance.fontScale);font.weight:Font.DemiBold;color:appearance.palette.text
            }
            Copy {
                visible:!page.answer.extension
                text:page.label("输入扩展名或选取文件。查询仅使用扩展名，不打开文件。推荐来自内置目录。")
            }
            Copy {
                text:page.answer.default||page.answer.executable||page.answer.identifier||page.label(page.answer.partial?"未核对":"未找到默认程序")
                visible:!!page.answer.extension; color:appearance.primaryForeground
                font.pixelSize:Math.round(16*appearance.fontScale)
                maximumLineCount:2;elide:Text.ElideMiddle
            }
            Copy {
                visible:!!page.answer.identifier
                text:[page.answer.identifier,page.answer.executable].filter(Boolean).join("  ·  ")
                maximumLineCount:2;elide:Text.ElideMiddle
            }
            Rectangle {Layout.fillWidth:true;height:1;color:appearance.palette.line}
            Copy {
                visible:!!page.answer.extension
                text:page.label("其他关联登记 · 可能包含失效项")
            }
            Flickable {
                Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                contentWidth:width;contentHeight:alternatives.implicitHeight
                ScrollBar.vertical:ScrollBar{width:5}
                Copy {
                    id:alternatives;width:parent.width-12
                    text:!page.answer.extension?"":page.answer.others?.length?page.answer.others.join("\n"):page.label("未发现其他登记")
                    color:appearance.palette.text
                }
            }
            Action {
                objectName:"sourceSuggest";visible:page.info.canSuggest;iconName:"store"
                text:"查看匹配软件";primary:true;onClicked:page.service.recommend()
            }
        }
    }
    RowLayout {
        Layout.fillWidth:true;spacing:8;visible:page.opener&&page.info.recommended
        Action {
            objectName:"backToAssociation";text:"返回关联";iconName:"previous"
            onClicked:page.service.check(page.service.currentExtension)
        }
        Copy {text:page.service.currentExtension+"  ·  "+page.label("显示 %1 项").replace("%1",page.rows.length)}
    }
    RowLayout {
        visible:!page.info.pending&&(!page.opener||page.info.recommended)
        Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:0;spacing:10
        GlassPanel {
            Layout.preferredWidth:page.rows.length?Math.round(page.width*.43):page.width
            Layout.fillWidth: !page.rows.length
            Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.centerIn:parent;width:parent.width-50;spacing:14;visible:!page.rows.length
                LineIcon { Layout.alignment:Qt.AlignHCenter;implicitWidth:30;implicitHeight:30;name:"search";ink:appearance.primaryForeground }
                Copy {
                    horizontalAlignment:Text.AlignHCenter
                    text:page.label(page.setup?"清单为空。在软件库中选择要带走的软件。":page.opener?"内置目录暂未收录这种格式。":"没有符合条件的软件来源。")
                }
                Action {
                    Layout.alignment:Qt.AlignHCenter;text:page.setup||page.opener?"浏览软件库":"清空筛选"
                    objectName:"sourceAll";onClicked:page.service.show("library")
                }
            }
            SelectionMarker {
                objectName:"sourceMarker"
                x:4
                y:items.y+items.originY-items.contentY+page.selectedIndex*(items.rowHeight+items.spacing)+(items.rowHeight-height)/2
                visible:page.selectedIndex>=0&&y>=items.y&&y+height<=items.y+items.height
            }
            ListView {
                id:items
                objectName:"sourceProducts"
                readonly property int rowHeight:Math.ceil(58*appearance.fontScale)
                visible:page.rows.length>0
                anchors.fill:parent;anchors.margins:8;anchors.leftMargin:13
                clip:true;spacing:4;model:page.rows;currentIndex:page.selectedIndex
                activeFocusOnTab:true;keyNavigationEnabled:false
                Keys.onDownPressed:page.pick(currentIndex+1)
                Keys.onUpPressed:page.pick(currentIndex-1)
                ScrollBar.vertical:ScrollBar{width:5}
                delegate:GlassButton {
                    id:row
                    required property var modelData
                    required property int index
                    objectName:"sourceProduct_"+modelData.key
                    width:Math.max(0,items.width-7);height:items.rowHeight
                    selected:index===page.selectedIndex;quiet:true;focusPolicy:Qt.NoFocus
                    Accessible.name:modelData.title+" · "+page.label(modelData.category)
                    onClicked:page.pick(index)
                    RowLayout {
                        anchors.fill:parent;anchors.leftMargin:10;anchors.rightMargin:10;spacing:10
                        LineIcon {
                            visible:!page.setup
                            implicitWidth:21;implicitHeight:21;name:row.modelData.icon
                            ink:row.selected?appearance.primaryForeground:appearance.palette.muted;scale:1+row.iconTravel*.09
                        }
                        Copy {visible:page.setup; Layout.fillWidth:false;text:String(row.index+1).padStart(2,"0")}
                        ColumnLayout {
                            Layout.fillWidth:true; Layout.minimumWidth:0;spacing:2
                            Copy {
                                text:row.modelData.title;elide:Text.ElideRight;wrapMode:Text.NoWrap
                                color:row.selected?appearance.primaryForeground:appearance.palette.text
                                font.pixelSize:Math.round(14*appearance.fontScale);font.weight:Font.DemiBold
                            }
                            Copy {
                                text:page.label(row.modelData.category)+"  ·  "+row.modelData.host
                                elide:Text.ElideRight;wrapMode:Text.NoWrap
                            }
                        }
                        LineIcon {
                            visible:!page.setup&&page.service.plan.includes(row.modelData.key)
                            implicitWidth:16;implicitHeight:16;name:"check";ink:appearance.primaryForeground
                        }
                    }
                    DarkTip {visible:row.hovered;text:row.modelData.title+"\n"+page.label(row.modelData.summary)}
                }
            }
        }
        GlassPanel {
            visible:!!page.selected.key;Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumWidth:0
            ColumnLayout {
                anchors.fill:parent;anchors.margins:14;spacing:10
                Flickable {
                    id:detail
                    Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                    contentWidth:width;contentHeight:facts.implicitHeight
                    ScrollBar.vertical:ScrollBar{width:5}
                    Connections {target:page;function onSelectedChanged(){detail.contentY=0}}
                    ColumnLayout {
                        id:facts;width:Math.max(0,detail.width-9);spacing:9
                        Copy {
                            text:page.selected.title||""
                            color:appearance.palette.text;font.pixelSize:Math.round(18*appearance.fontScale);font.weight:Font.DemiBold
                        }
                        Copy {text:page.label(page.selected.summary);color:appearance.primaryForeground}
                        Rectangle {Layout.fillWidth:true;height:1;color:appearance.palette.line}
                        Copy {text:page.label("官方来源")+"   ·   "+(page.selected.reviewed||"")}
                        Copy {text:page.selected.website||"";color:appearance.palette.text;wrapMode:Text.WrapAnywhere}
                        Copy {text:page.label("常见格式");visible:!!page.selected.extensions?.length}
                        Copy {text:(page.selected.extensions||[]).join("   ");visible:!!text;color:appearance.palette.text}
                        Copy {text:page.label("请在官网核对版本、系统要求和许可。内置目录不检查已安装软件更新。")}
                    }
                }
                RowLayout {
                    visible:page.setup;Layout.fillWidth:true
                    Action {
                        objectName:"moveSourceUp"; text:"上移";quiet:true
                        enabled:page.available&&page.selectedIndex>0
                        onClicked:{page.chosenKey=page.selected.key;page.service.move(page.chosenKey,-1)}
                    }
                    Action {
                        objectName:"moveSourceDown";text:"下移";quiet:true
                        enabled:page.available&&page.selectedIndex+1<page.rows.length
                        onClicked:{page.chosenKey=page.selected.key;page.service.move(page.chosenKey,1)}
                    }
                }
                Flow {
                    Layout.fillWidth:true; Layout.preferredHeight:implicitHeight;spacing:7
                    Action {
                        objectName:"sourcePackage"
                        visible:!!page.selected.key&&page.packages.supported.includes(page.selected.key)
                        text:"核对安装包";iconName:page.compact?"":"download";primary:true
                        onClicked:page.packages.present(page.selected.key)
                    }
                    Action {
                        objectName:"setupBatch";visible:page.setup
                        text:page.packages.resumable?"继续装机":"分批装机"
                        iconName:page.compact?"":"layers";primary:!page.packages.supported.includes(page.selected.key||"")
                        onClicked:page.packages.present("")
                    }
                    Action {
                        objectName:"sourceWebsite";text:"打开官网";iconName:page.compact?"":"external"
                        primary:!page.setup&&!page.packages.supported.includes(page.selected.key||"")
                        onClicked:page.service.openOfficial(page.selected.key)
                    }
                    Action {
                        objectName:"sourceToggle";text:page.added?"移出清单":"加入清单";iconName:page.compact?"":page.added?"close":"check"
                        onClicked:page.service.toggle(page.selected.key)
                    }
                }
            }
        }
    }
}
