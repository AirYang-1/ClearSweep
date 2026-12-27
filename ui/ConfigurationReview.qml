import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id:review
    objectName:"configDiff"
    spacing:10
    readonly property var report:backend.configReview
    readonly property var all:report.changes||[]
    readonly property bool undo:!!report.undo
    readonly property var available:all.map((r,n)=>r.block?-1:n).filter(n=>n>=0)
    property var picked:[]
    readonly property var kinds:({column:"显示列",grouped:"软件清单",group:"分组",favorite:"收藏",path:"排除路径",registry:"排除登记"})
    readonly property var blocks:({failed:"未写入",pending:"尚未核实",locked:"撤回结果待核对",undone:"已撤回",
        unmatched:"无法匹配当前软件",conflict:"当前值已变化"})
    readonly property var shown:{
        const word=search.text.trim().toLowerCase()
        const result=[]
        for(let n=0;n<all.length;++n){
            const r=all[n]
            const title=label(kinds[r.kind])+" · "+(r.kind==="column"||r.kind==="grouped"?label(r.target):r.target)
            const old=display(r,r.before)
            const value=display(r,r.after)
            const info=r.block?label(blocks[r.block]||"无法核验"):""
            if(word && ![title,old,value,info].join(" ").toLowerCase().includes(word))continue
            const reverse=undo && (!r.block || report.receipt)
            result.push({n:n,title:title,diff:reverse?value+" → "+old:old+" → "+value,
                note:info+(r.block==="conflict"?" · "+label("当前值")+"  "+display(r,r.current):""),locked:!!r.block})
        }
        return result
    }
    readonly property var selectable:shown.filter(r=>!r.locked).map(r=>r.n)
    readonly property bool allSelected:selectable.length>0&&selectable.every(n=>selection.has(n))
    readonly property var selection:new Set(picked)
    readonly property int hiddenCount:picked.length-selectable.filter(n=>selection.has(n)).length
    readonly property bool hasRules:all.some(row=>["path","registry"].includes(row.kind))
    function label(text){return appearance.localized(text,appearance.language)}
    function display(row,value){
        if(row.kind==="group")return value||label("未分组")
        if(row.kind==="favorite")return label(value?"已收藏":"未收藏")
        if(row.kind==="path"||row.kind==="registry")return label(value?"已排除":"未排除")
        return label(row.kind==="column"?(value?"已显示":"已隐藏"):(value?"已开启":"已关闭"))
    }
    function selectVisible(){
        const left=new Set(picked)
        const remove=allSelected
        for(const n of selectable)if(remove)left.delete(n);else left.add(n)
        picked=Array.from(left)
    }
    Component.onCompleted:picked=undo?[]:available.slice()
    component Caption:Text {
        Layout.fillWidth:true; Layout.minimumWidth:0;wrapMode:Text.Wrap
        color:appearance.palette.muted;textFormat:Text.PlainText
        font.pixelSize:Math.round(13*appearance.fontScale)
    }
    GlassPanel {
        Layout.fillWidth:true
        implicitHeight:summary.implicitHeight+22
        ColumnLayout {
            id:summary; anchors.fill:parent; anchors.margins:11;spacing:5
            Caption {
                color:appearance.palette.text;maximumLineCount:1;elide:Text.ElideMiddle
                text:review.label("当前账户 · ClearSweep 配置")+"   /   "+(review.undo
                     ?(review.report.caption||"").slice(0,19).replace("T"," "):review.report.caption||"")
                HoverHandler {id:captionHover}
                DarkTip {visible:captionHover.hovered&&parent.truncated;text:parent.text}
            }
            Caption {
                text:review.label(review.report.receipt?"这是撤回记录，只供核对。":!review.hasRules?
                    (review.undo?"只恢复仍与本次导入一致的值。手动修改和未选项目会保留。":"仅应用勾选的偏好。可在操作记录里核对并撤回。"):review.undo?
                    "仅可恢复仍匹配的项目。撤回排除规则后，后续扫描会重新检查相应位置。":
                    "只写入勾选的本机偏好。排除项只改变后续扫描范围，不改系统登记。")
            }
            Caption {
                visible:!!review.report.skipped
                text:review.label("已跳过 %1 条重复或未匹配的记录").arg(review.report.skipped||0)
            }
        }
    }
    RowLayout {
        Layout.fillWidth:true;spacing:8
        TextField {
            id:search;objectName:"configReviewSearch"
            Layout.fillWidth:true;Layout.minimumWidth:0;implicitHeight:34;leftPadding:31;rightPadding:31
            font.pixelSize:Math.round(13*appearance.fontScale);selectByMouse:true
            color:appearance.palette.text;placeholderTextColor:appearance.palette.muted
            placeholderText:review.label("搜索变更");Accessible.name:placeholderText
            GlassButton {
                objectName:"clearConfigSearch";anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter
                width:30;height:30;iconName:"close";quiet:true;visible:!!search.text;onClicked:search.clear()
                Accessible.name:review.label("清空搜索")
            }
            background:Rectangle {
                color:Qt.alpha(appearance.palette.overlay,.08);radius:9
                border.color:search.activeFocus?appearance.primaryForeground:appearance.palette.line
                LineIcon {anchors.verticalCenter:parent.verticalCenter;x:9;width:14;height:14;name:"search";ink:appearance.palette.muted}
            }
        }
        GlassButton {
            objectName:"configReviewSelect";implicitHeight:34;quiet:true;sideInset:9
            text:review.allSelected?"取消匹配项":"选择匹配项"
            visible:review.available.length>0;enabled:review.selectable.length>0
            onClicked:review.selectVisible()
        }
        Text {
            objectName:"configReviewCount"
            text:review.label("选中 %1 / %2").arg(review.picked.length).arg(review.all.length)
            color:appearance.primaryForeground;font.pixelSize:Math.round(13*appearance.fontScale)
        }
    }
    ListView {
        id:rows;objectName:"configReviewRows"
        Layout.fillWidth:true;Layout.fillHeight:true;model:review.shown;spacing:5;clip:true
        ScrollBar.vertical:ScrollBar {width:6;active:size<1;policy:ScrollBar.AsNeeded}
        onModelChanged:positionViewAtBeginning()
        delegate:GlassCheckBox {
            id:item
            required property var modelData
            objectName:"configCheck"+modelData.n
            width:ListView.view.width-13
            height:Math.max(62,labels.implicitHeight+19)
            enabled:!modelData.locked
            checked:review.selection.has(modelData.n)
            leftPadding:10;rightPadding:11
            Accessible.name:modelData.title+"  "+modelData.diff+"  "+modelData.note
            onClicked:review.picked=checked?review.picked.concat([modelData.n]):review.picked.filter(n=>n!==modelData.n)
            background:Rectangle {
                radius:10
                color:item.checked?Qt.alpha(appearance.primaryColor,.105):Qt.alpha(appearance.palette.overlay,item.hovered ? .09 : .04)
                border.color:item.visualFocus?appearance.palette.focus:item.hovered?Qt.alpha(appearance.primaryForeground,.35):"transparent"
                Behavior on color {ColorAnimation {duration:Math.round(125*appearance.motionScale)}}
            }
            contentItem:Item {
                ColumnLayout {
                    id:labels;anchors.left:parent.left;anchors.leftMargin:32;anchors.verticalCenter:parent.verticalCenter
                    width:parent.width-32;spacing:3
                    Caption {
                        objectName:"configTarget"+item.modelData.n
                        text:item.modelData.title;color:appearance.palette.text
                    }
                    Caption {
                        objectName:"configDelta"+item.modelData.n
                        text:item.modelData.diff;color:item.checked?appearance.primaryForeground:appearance.palette.muted
                    }
                    Caption {
                        objectName:"configBlock"+item.modelData.n
                        text:item.modelData.note;visible:!!text;color:appearance.palette.warning
                    }
                }
            }
        }
        Caption {
            anchors.centerIn:parent;width:parent.width-10;horizontalAlignment:Text.AlignHCenter
            visible:!rows.count;text:review.label("没有匹配的变更")
        }
    }
    Caption {
        visible:review.undo || review.hiddenCount>0
        text:review.hiddenCount>0?review.label("搜索隐藏了 %1 个已选项，清空搜索后再确认。").arg(review.hiddenCount):
            review.label(review.available.length?"勾选要恢复的项目，确认时会再次核对当前值。":"这条记录没有可撤回的项目。")
        color:review.hiddenCount?appearance.palette.warning:appearance.palette.muted
    }
}
