import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

GlassDialog {
    id:dialog
    objectName:"inventoryCliDialog"
    property int format:0
    property bool copied:false
    property int scope:0
    property int order:0
    readonly property var orders:backend.inventorySortOptions(scope)
    function label(value) { return appearance.localized(value,appearance.language) }
    modal:true; focus:true; parent:Overlay.overlay; anchors.centerIn:parent
    width:Math.min(746,parent.width-42)
    height:Math.min(548,parent.height-38)
    padding:20
    onAboutToShow:{format=0; copied=false; scope=backend.category===backend.usageCategory?0:backend.category; order=backend.sortMode}
    Overlay.modal:Rectangle { color:"#99060609"; radius:18 }
    contentItem: Loader {
        active:dialog.visible
        sourceComponent:ColumnLayout {
            spacing:12
            RowLayout {
                spacing:10
                LineIcon { name:"export"; ink:appearance.primaryForeground }
                Text {
                    Layout.fillWidth:true; wrapMode:Text.Wrap
                    font.pixelSize:Math.round(18*appearance.fontScale); font.weight:Font.DemiBold
                    color:appearance.palette.text; text:dialog.label("命令行用法")
                }
                Repeater {
                    model:["JSON","CSV","HTML"]
                    delegate:GlassButton {
                        required property int index
                        required property string modelData
                        objectName:"cliFormat"+index; text:modelData; implicitHeight:34
                        selected:dialog.format===index; quiet:!selected
                        onClicked:{dialog.format=index;dialog.copied=false}
                    }
                }
            }
            Text {
                Layout.fillWidth:true; wrapMode:Text.Wrap
                color:appearance.palette.text; font.pixelSize:Math.round(13*appearance.fontScale)
                text:dialog.label("在 ClearSweep.exe 所在目录打开 PowerShell。调整示例不会改变清单，搜索框内容不会被复制。")
            }
            RowLayout {
                Layout.fillWidth:true; spacing:10
                Text { text:dialog.label("软件分类"); color:appearance.palette.muted; font.pixelSize:Math.round(12*appearance.fontScale) }
                StartupFilter {
                    objectName:"cliScope"; itemPrefix:"cliScopeItem"
                    Layout.fillWidth:true; Layout.minimumWidth:0
                    readonly property var scopes:backend.categoryItems.filter(t=>t.category!==backend.usageCategory)
                    model:scopes.map(t=>t.label)
                    currentIndex:scopes.findIndex(t=>t.category===dialog.scope)
                    onActivated:index=>{
                        dialog.scope=scopes[index].category
                        if (!dialog.orders.some(t=>t.mode===dialog.order)) dialog.order=0
                        dialog.copied=false
                    }
                }
                Text { text:dialog.label("软件排序"); color:appearance.palette.muted; font.pixelSize:Math.round(12*appearance.fontScale) }
                StartupFilter {
                    objectName:"cliOrder"; itemPrefix:"cliOrderItem"
                    Layout.fillWidth:true; Layout.minimumWidth:0
                    model:dialog.orders.map(t=>t.label)
                    currentIndex:dialog.orders.findIndex(t=>t.mode===dialog.order)
                    onActivated:index=>{dialog.order=dialog.orders[index].mode;dialog.copied=false}
                }
            }
            GlassPanel {
                Layout.fillWidth:true; Layout.fillHeight:true; radius:12
                ScrollView {
                    anchors.fill:parent; anchors.margins:10; clip:true
                    contentWidth:availableWidth; ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
                    TextArea {
                        objectName:"cliExample"; selectByMouse:true; readOnly:true
                        wrapMode:TextEdit.Wrap; textFormat:TextEdit.PlainText
                        text:backend.inventoryCommand(dialog.scope,dialog.order,dialog.format)
                        color:appearance.palette.text; font.family:"Consolas"
                        font.pixelSize:Math.round(14*appearance.fontScale)
                        background:null
                    }
                }
            }
            Text {
                objectName:"cliPrivacy"; Layout.fillWidth:true; wrapMode:Text.Wrap
                text:dialog.label(["JSON 包含稳定标识和列表日期，不含卸载命令。",
                    "CSV 包含安装路径和卸载命令，请妥善保管。","HTML 只显示摘要，不含安装路径和卸载命令。"][dialog.format])
                font.pixelSize:Math.round(13*appearance.fontScale)
                color:dialog.format===1?appearance.palette.warning:appearance.primaryForeground
            }
            Text {
                Layout.fillWidth:true; wrapMode:Text.Wrap
                font.pixelSize:Math.round(12*appearance.fontScale); color:appearance.palette.muted
                text:dialog.label("仅查询清单。输出文件必须是新文件。可加 --search 关键词筛选名称、发布者或路径。")
                    + "\n"+dialog.label("退出码 0 成功，2 参数无效，3 账户或清单不可用，4 无法输出。")
            }
            RowLayout {
                Layout.fillWidth:true; spacing:10
                Item { Layout.fillWidth:true }
                GlassButton {objectName:"closeCli";text:"关闭";quiet:true;onClicked:dialog.close()}
                GlassButton {
                    objectName:"copyCli"; text:dialog.copied?"已复制":"复制示例"; primary:true
                    iconName:dialog.copied?"check":"copy"
                    onClicked:{backend.copyInventoryCommand(dialog.scope,dialog.order,dialog.format);dialog.copied=true}
                }
            }
        }
    }
}
