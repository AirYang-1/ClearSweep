import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id: dialog
    objectName: "serviceTaskDetails"
    required property var sourceView
    signal locateRequested(string code)
    readonly property var item: visible ? sourceView.selected : null
    readonly property bool service: !!item && item.kind==="service"
    readonly property var triggerNames: ({boot:"系统启动",logon:"用户登录",time:"指定时间",calendar:"日历计划",
        registration:"任务注册",idle:"空闲触发",session:"会话状态变化",event:"事件触发",wnf:"WNF 状态变化",other:"其他触发器"})
    readonly property var prerequisites: ({ac:"接通电源",idle:"计算机空闲",network:"网络可用"})
    readonly property var related: {
        if (!service) return []
        const codes = new Set(sourceView.entries.filter(r=>r.kind==="service").map(r=>r.code.toLowerCase()))
        return Array.from(new Set(item.requires.concat(item.requiredBy))).filter(code=>codes.has(code.toLowerCase()))
    }
    function label(value) {return appearance.localized(value,appearance.language)}
    function triggers(row) {
        return (row.triggers||[]).map(t=>{
            const parts=t.split(":")
            return label(triggerNames[parts[0]]||"其他触发器") + (parts[1]? " ("+label("已禁用")+")":"")
        }).join(" · ") || label("未配置触发器")
    }
    function conditions(row) {
        return (row.conditions||[]).map(code=>label(prerequisites[code])).join(" · ") || label("未发现所列条件")
    }
    function dependencies(row) {
        return !row.complete?label("依赖读取受限")
            :label("依赖 %1 项 · 依赖组 %2 个 · 被 %3 项引用").arg(row.requires.length).arg(row.groups.length).arg(row.requiredBy.length)
    }
    function names(values,ok) {
        return values.length ? values.join(" · ") : label(ok ? "未发现" : "无法确认")
    }
    readonly property var fields: {
        if (!item) return []
        const rows=[
            [service?"服务名称":"任务路径",item.code],
            ["运行状态",sourceView.runtime(item)+" · "+sourceView.state(item)],
            ["执行账户",sourceView.account(item)]
        ]
        if(service) {
            rows.push(["直接依赖",names(item.requires,item.complete)])
            rows.push(["依赖的加载顺序组",names(item.groups,item.complete)])
            rows.push(["依赖此服务",names(item.requiredBy,!sourceView.incomplete)])
        } else {
            rows.push(["触发器",triggers(item)])
            rows.push(["启动条件",conditions(item)])
        }
        rows.push(["所属软件",(item.owner ? item.owner+" · ":"")+sourceView.proof(item)])
        rows.push(["目标路径",item.target || "—"])
        return rows
    }
    modal:true; focus:true; parent:Overlay.overlay; anchors.centerIn:parent
    width:Math.min(706,parent.width-44); height:Math.min(524*appearance.fontScale,parent.height-40)
    padding:22
    onAboutToShow:{relatedBox.currentIndex=0;scroll.contentItem.contentY=0}
    onItemChanged: if(visible && !item) close()
    Overlay.modal:Rectangle {color:"#99060609";radius:18}
    contentItem:ColumnLayout {
        spacing:13
        RowLayout {
            spacing:11; Layout.fillWidth:true
            LineIcon {name:dialog.service?"layers":"clock"; ink:appearance.primaryForeground}
            Text {
                Layout.fillWidth:true;Layout.minimumWidth:0
                font.pixelSize:Math.round(18*appearance.fontScale);font.weight:Font.DemiBold
                text:dialog.item?.name||dialog.label("运行详情");color:appearance.palette.text
                elide:Text.ElideMiddle;textFormat:Text.PlainText
            }
            Text {
                text:dialog.label(dialog.service?"服务":"计划任务")
                color:appearance.primaryForeground;font.pixelSize:Math.round(13*appearance.fontScale)
            }
        }
        Text {
            objectName:"runtimeLimit"
            color:dialog.sourceView.incomplete ? appearance.palette.warning : appearance.palette.muted
            font.pixelSize:Math.round(12*appearance.fontScale);wrapMode:Text.Wrap;Layout.fillWidth:true
            text:(dialog.sourceView.incomplete?dialog.label("部分结果")+" · ":"")+dialog.label(dialog.service
                ?"依赖来自服务配置。反向引用仅包括已读取的直接依赖，不展开驱动或服务组。"
                :"仅核对电源、空闲和网络条件。实际能否运行还取决于账户、时间和其他设置。")
        }
        Rectangle {
            Layout.fillHeight:true;Layout.fillWidth:true
            color:Qt.alpha(appearance.palette.overlay,.04);border.color:appearance.palette.line;radius:11
            ScrollView {
                id:scroll;anchors.fill:parent;anchors.margins:14;clip:true
                ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                ColumnLayout {
                    width:scroll.availableWidth-12;spacing:14
                    Repeater {
                        model:dialog.fields
                        delegate:RowLayout {
                            required property var modelData
                            required property int index
                            Layout.fillWidth:true;spacing:16
                            Text {
                                Layout.preferredWidth:Math.round(140*appearance.fontScale);Layout.alignment:Qt.AlignTop
                                text:dialog.label(modelData[0]);wrapMode:Text.Wrap;color:appearance.palette.muted
                                font.pixelSize:Math.round(13*appearance.fontScale)
                            }
                            Text {
                                objectName:"runtimeField"+index;Layout.fillWidth:true;Layout.minimumWidth:0
                                text:modelData[1];wrapMode:Text.Wrap;textFormat:Text.PlainText
                                color:index===1?appearance.primaryForeground:appearance.palette.text
                                font.pixelSize:Math.round(13*appearance.fontScale)
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            visible:dialog.related.length>0
            Text {
                text:dialog.label("关联服务"); color:appearance.palette.muted
                font.pixelSize:Math.round(13*appearance.fontScale)
            }
            StartupFilter {
                id:relatedBox; objectName:"relatedService"; itemPrefix:"relatedService_"
                translateItems:false;Layout.fillWidth:true;Layout.minimumWidth:0
                model:dialog.related
            }
            GlassButton {
                objectName:"locateRelated";text:"在清单定位";implicitHeight:35;quiet:true
                enabled:!!relatedBox.currentText
                onClicked:{const code=relatedBox.currentText; dialog.close();dialog.locateRequested(code)}
            }
        }
        RowLayout {
            Layout.fillWidth:true
            GlassButton {
                objectName:"openNativeConsole";iconName:"external";implicitHeight:36;quiet:true
                text:dialog.service?"打开服务控制台":"打开任务计划程序"
                enabled:!!dialog.item&&!backend.busy
                onClicked:backend.openServiceConsole(dialog.item.sourceIndex)
            }
            Item {Layout.fillWidth:true}
            GlassButton {objectName:"closeRuntime";text:"关闭";primary:true;implicitHeight:36;onClicked:dialog.close()}
        }
    }
}
