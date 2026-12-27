import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id:page
    objectName:"advancedEvidencePage"
    spacing:10
    readonly property var report:backend.advancedReport
    readonly property var entries:report.items||[]
    readonly property var kinds:["","service","com","association","msi"]
    readonly property var titles:["全部类型","服务","COM","文件关联","MSI"]
    readonly property var roles:({binary:"服务程序",library:"服务模块",inproc:"进程内 COM",local:"进程外 COM",
        open:"打开命令",component:"MSI 组件",product:"MSI 产品"})
    readonly property var states:({running:"正在运行",paused:"已暂停",pending:"状态切换中",stopped:"已停止",
        installed:"已安装",source:"从源运行",absent:"组件未安装",registered:"登记存在",removed:"已移除",unknown:"无法确认"})
    readonly property var reasons:({inventory:"清单读取不完整",changed:"目标已变化，请返回并刷新残留",excluded:"已跳过排除项",
        folder:"没有可核对的安装目录",service:"服务读取受限",dependency:"依赖读取受限",parameters:"部分服务参数受限",
        classes:"部分类型登记受限",com:"COM 读取受限",association:"关联读取受限",msi:"MSI 读取受限",
        "msi-limit":"MSI 已达核对上限",limit:"已达扫描上限",failed:"读取失败"})
    readonly property string incomplete:[report.stopped?label(report.stopped):"",
        ...(report.gaps||[]).map(k=>label(reasons[k]||"无法确认"))].filter(Boolean).join(" · ")
    readonly property string origin:label(({live:"当前软件登记",history:"历史安装记录",receipt:"MSI 卸载回执"})[report.origin]||"无法确认")
    readonly property bool compact:width<740*appearance.fontScale
    readonly property var current:list.currentItem?list.currentItem.row:null
    readonly property var rows:{
        const words=query.text.toLowerCase().trim().split(/\s+/).filter(Boolean)
        const kind=kinds[category.currentIndex]
        const out=[]
        for(let n=0;n<entries.length;++n){
            const r=entries[n]
            if(kind && kind!==r.kind)continue
            if(mode.currentIndex===1&&!r.shared)continue
            if(mode.currentIndex===2&&r.status!=="missing")continue
            if(mode.currentIndex===3&&!r.partial&&!r.references.length&&!r.needs.length)continue
            if(words.length) {
                const text=[r.name,r.source,r.target,r.references.join(" "),r.needs.join(" "),label(roles[r.role]),label(states[r.use])].join(" ").toLowerCase()
                if(!words.every(w=>text.includes(w)))continue
            }
            out.push(Object.assign({sourceIndex:n},r))
        }
        return out
    }
    function label(value){return appearance.localized(value,appearance.language)}
    function summary(r){
        return [label(roles[r.role]),label(states[r.use]),
            r.start?label(({auto:"自动启动",manual:"手动启动",disabled:"已禁用",unknown:"无法确认"})[r.start]):"",
            r.status==="missing"?label("目标缺失"):"",
            r.shared?label("可能共用"):"",r.partial?label("部分结果"):""].filter(Boolean).join(" · ")
    }
    function section(r){
        if(r.kind==="service")return "引用该服务"
        if(r.kind==="com")return "Shell 或委托引用"
        if(r.kind==="association")return "关联扩展名登记"
        return "其他 MSI 客户端"
    }
    function explain(r) {
        if(r.kind==="service")return "路径位于安装目录内。服务的依赖关系仅包含已读取的直接引用。"
        if(r.kind==="com")return "服务器路径位于安装目录内。引用仅列可见的 Shell 或打开命令登记，未加载 COM。"
        if(r.kind==="association")return "打开命令指向安装目录。登记关系不能证明当前默认打开方式。"
        return r.role==="product"?"按产品代码与安装范围核对。":"按 Windows Installer 的组件和客户端登记核对。"
    }
    component Note:Text {
        Layout.fillWidth:true; Layout.minimumWidth:0
        textFormat:Text.PlainText;wrapMode:Text.Wrap
        font.pixelSize:Math.round(12*appearance.fontScale)
        color:appearance.palette.muted
    }
    GlassPanel {
        Layout.fillWidth:true;implicitHeight:header.implicitHeight+24
        RowLayout {
            id:header;anchors.fill:parent;anchors.margins:12;spacing:12
            GlassButton {objectName:"evidenceBack";text:"返回审阅";iconName:"previous"
                quiet:true;implicitHeight:34;enabled:!backend.busy;onClicked:backend.closeEvidence()}
            ColumnLayout {
                Layout.fillWidth:true;Layout.minimumWidth:0;spacing:4
                Note {
                    text:page.label("高级证据")+" · "+backend.cleanupName
                    color:appearance.palette.text;font.pixelSize:Math.round(15*appearance.fontScale);font.weight:Font.DemiBold
                    maximumLineCount:1; elide:Text.ElideRight
                }
                Note {
                    objectName:"advancedScope"
                    text:backend.busy&&!page.report.items?page.label("正在核对高级证据…"):page.origin+" · "+(page.incomplete
                        ?page.label("部分结果")+" · "+page.incomplete:page.label("仅供核对，不加入清理"))
                    color:page.incomplete?appearance.palette.warning:appearance.palette.muted
                    maximumLineCount:3;elide:Text.ElideRight
                    HoverHandler{id:scopeHover}
                    DarkTip {visible:scopeHover.hovered&&parent.truncated;text:parent.text}
                }
            }
            GlassButton {objectName:"evidenceRefresh";iconName:"refresh";text:page.compact?"":"重新核对";quiet:true;implicitHeight:34
                Accessible.name:page.label("重新核对");enabled:!backend.busy;onClicked:backend.refresh()}
        }
    }
    RowLayout {
        Layout.fillWidth:true;spacing:9
        StartupFilter {
            id:category;objectName:"evidenceType";itemPrefix:"evidenceType_"
            translateItems:false;implicitWidth:Math.round(153*appearance.fontScale)
            Accessible.name:page.label("高级类型")
            model:page.titles.map((title,i)=>page.label(title)+" · "+page.entries.filter(r=>!i||r.kind===page.kinds[i]).length)
        }
        StartupFilter {
            id:mode;objectName:"evidenceState";itemPrefix:"evidenceState_"
            Accessible.name:page.label("按证据筛选")
            model:["全部状态","可能共用","目标缺失","有关联引用"]
        }
        TextField {
            id:query;objectName:"evidenceSearch";Layout.fillWidth:true;Layout.minimumWidth:0;implicitHeight:35
            color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
            placeholderText:page.label(page.compact?"搜索":"名称、路径、组件或引用")
            font.pixelSize:Math.round(12*appearance.fontScale);selectByMouse:true;leftPadding:34;rightPadding:8
            Accessible.name:page.label("按证据筛选")
            Keys.onEscapePressed:clear()
            background:Rectangle {
                radius:9;color:Qt.alpha(appearance.palette.overlay,.08)
                border.color:query.activeFocus?appearance.primaryForeground:appearance.palette.line
                LineIcon {x:10;anchors.verticalCenter:parent.verticalCenter;width:15;height:15;name:"search";ink:appearance.palette.muted}
            }
        }
    }
    RowLayout {
        Layout.fillWidth:true; Layout.fillHeight:true;spacing:11
        GlassPanel {
            Layout.fillWidth:true;Layout.fillHeight:true
            ListView {
                id:list;objectName:"evidenceList"
                anchors.fill:parent;anchors.margins:9;clip:true;spacing:3
                ScrollBar.vertical: ScrollBar {width:6}
                model:page.rows
                onModelChanged:{currentIndex=page.rows.length?0:-1;positionViewAtBeginning()}
                delegate:Item {
                    required property var modelData
                    required property int index
                    id:entry;readonly property var row:modelData
                    objectName:"advancedRow_"+row.sourceIndex
                    width:ListView.view.width-6;height:Math.round((appearance.compactRows?46:55)*appearance.fontScale)
                    readonly property bool selected:ListView.isCurrentItem
                    Accessible.role:Accessible.ListItem;Accessible.name:row.name+" · "+page.summary(row)
                    Accessible.onPressAction:list.currentIndex=index
                    Rectangle {
                        anchors.fill:parent;anchors.leftMargin:9;radius:10
                        color:hover.hovered?Qt.alpha(appearance.palette.overlay,.06):"transparent"
                        Behavior on color { ColorAnimation {duration:Math.round(125*appearance.motionScale)} }
                    }
                    SelectionRow {anchors.fill:parent;visible:entry.selected;cornerRadius:10}
                    ColumnLayout {
                        anchors.fill:parent;anchors.margins:7;anchors.leftMargin:19;spacing:3
                        Note {text:entry.row.name;color:appearance.palette.text;maximumLineCount:1;elide:Text.ElideMiddle;wrapMode:Text.NoWrap}
                        Note {
                            text:page.summary(entry.row);maximumLineCount:1;elide:Text.ElideRight;wrapMode:Text.NoWrap
                            color:entry.row.shared||entry.row.status==="missing"?appearance.palette.warning:appearance.palette.muted
                        }
                    }
                    HoverHandler {id:hover;cursorShape:Qt.PointingHandCursor}
                    TapHandler {onTapped:list.currentIndex=entry.index}
                    DarkTip {visible:hover.hovered;text:entry.row.name+"\n"+page.summary(entry.row)+"\n"+entry.row.source}
                }
                Note {
                    visible:!list.count;anchors.centerIn:parent;width:parent.width-26;horizontalAlignment:Text.AlignHCenter
                    text:page.label(backend.busy?"正在核对高级证据…":category.currentIndex===4&&page.report.installer==="none"
                        ?"没有已核验的 MSI 产品代码":page.incomplete?"在已读取范围内没有匹配项":"没有匹配的证据")
                }
            }
        }
        GlassPanel {
            Layout.preferredWidth:page.width*.45;Layout.minimumWidth:240;Layout.fillHeight:true
            ColumnLayout {
                anchors.fill:parent;anchors.margins:14;spacing:10
                Note {text:page.label("证据详情");font.weight:Font.DemiBold;color:appearance.palette.text}
                ScrollView {
                    id:detail;Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                    ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                    Connections {target:page;function onCurrentChanged(){detail.contentItem.contentY=0}}
                    ColumnLayout {
                        width:detail.availableWidth-10;spacing:9
                        Note {objectName:"advancedName";text:page.current?.name||page.label("仅供核对，不加入清理");color:appearance.primaryForeground}
                        Note {visible:!!page.current;text:page.current?page.summary(page.current):""}
                        Note {visible:!!page.current;text:page.current?page.label(page.explain(page.current)):""}
                        Note {visible:!!page.current && (page.current.shared||page.current.partial)
                            color:appearance.palette.warning;text:page.label("可能存在共用关系或引用不完整，请保留并核对。")}
                        Repeater {
                            model:{
                                const r=page.current
                                if(!r)return []
                                const out=[[page.label("来源")+(r.view?" · "+(r.view==="both"?"32 / 64":r.view)+" bit":""),r.source]]
                                if(r.target)out.push([page.label("目标路径")+" · "+page.label(({missing:"目标缺失",present:"目标存在",unknown:"无法确认"})[r.status]),r.target])
                                if(r.needs.length)out.push([page.label("直接依赖"),r.needs.join("\n")])
                                if(r.role!=="product")out.push([page.label(page.section(r)),r.references.join("\n")||page.label("当前范围内未发现")])
                                return out
                            }
                            delegate:ColumnLayout {
                                required property var modelData
                                required property int index
                                Layout.fillWidth:true;Layout.minimumWidth:0;spacing:3
                                Note {text:modelData[0];color:appearance.palette.text;font.weight:Font.DemiBold}
                                Note {objectName:"advancedField"+index;text:modelData[1]}
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth:true
                    GlassButton {objectName:"copyEvidenceSource";Layout.fillWidth:true
                        text:"复制来源";implicitHeight:33;sideInset:9;quiet:true
                        enabled:!!page.current&&!backend.busy;onClicked:backend.copyEvidence(page.current.sourceIndex,"source")}
                    GlassButton {objectName:"copyEvidenceTarget";Layout.fillWidth:true
                        text:"复制目标";implicitHeight:33;sideInset:9;quiet:true
                        enabled:!!page.current?.target&&!backend.busy;onClicked:backend.copyEvidence(page.current.sourceIndex,"target")}
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth:true;spacing:12
        Note {text:page.label("路径或登记匹配不能证明文件可删除。")}
        Text {text:page.label("显示 %1 / %2 项").arg(page.rows.length).arg(page.entries.length)
            color:appearance.primaryForeground;font.pixelSize:Math.round(12*appearance.fontScale)}
    }
}
