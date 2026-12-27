import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: bar
    readonly property var review: backend.driverReview
    readonly property bool narrow: width<754*appearance.fontScale
    readonly property var group: review.filters.find(row=>row.key===review.current) || ({})
    readonly property int count: backend.maintenanceRows.length
    function label(value) { return appearance.localized(value || "",appearance.language) }
    spacing: 8

    Connections {
        target:bar.review
        function onSearchReset() { search.clear() }
    }
    TextField {
        id:search
        objectName:"driverQuery"
        Layout.fillWidth:true; Layout.minimumWidth:42; implicitHeight:36
        color:appearance.palette.text; placeholderTextColor:appearance.palette.muted
        placeholderText:bar.label(bar.narrow?"搜索驱动包":"搜索 INF、提供商、类别或版本")
        font.pixelSize:Math.round(13*appearance.fontScale)
        enabled:!backend.busy; maximumLength:180; selectByMouse:true
        leftPadding:34;rightPadding:34
        onTextEdited:bar.review.search(text)
        background:Rectangle {
            radius:10; color:Qt.alpha(appearance.palette.panel,appearance.glassOpacity)
            border.color:search.activeFocus?appearance.palette.focus:appearance.palette.line
            LineIcon {name:"search"; width:16;height:16;x:10;anchors.verticalCenter:parent.verticalCenter;ink:appearance.palette.muted}
        }
        GlassButton {
            objectName:"driverClear"
            visible:!!search.text.length;anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter
            width:32;height:32;iconName:"close";quiet:true;sideInset:5
            Accessible.name:bar.label("清空搜索")
            onClicked:{search.clear();bar.review.search("");search.forceActiveFocus()}
        }
    }
    GlassButton {
        id:filter
        objectName:"driverFilter"; enabled:!backend.busy
        iconName:"chevron";implicitHeight:35;sideInset:9
        text:bar.label(bar.group.title)+"  ·  "+bar.count
        translateLabel:false
        onClicked:options.open()
        GlassPopup {
            id:options
            y:filter.height+4;x:filter.width-width
            width:Math.max(filter.width,Math.round(202*appearance.fontScale))
            implicitHeight:entries.implicitHeight+topPadding+bottomPadding
            contentItem:Column {
                id:entries
                Repeater {
                    model:bar.review.filters
                    delegate:GlassMenuItem {
                        required property var modelData
                        objectName:"driverGroup_"+modelData.key; width:entries.width
                        text:modelData.title;highlighted:modelData.key===bar.review.current
                        onClicked:{options.close();bar.review.filter(modelData.key)}
                    }
                }
            }
        }
    }
    GlassButton {
        objectName:"driverReport"; implicitHeight:35;sideInset:9
        visible:!!bar.review.lastReport;enabled:!backend.busy
        iconName:"file";text:bar.narrow?"":"查看结果"
        Accessible.name:bar.label("查看结果")
        onClicked:bar.review.showReport()
        DarkTip {visible:parent.hovered;text:bar.label(bar.review.lastReport)}
    }
    GlassButton {
        objectName:"driverGuide"; enabled:!backend.busy; implicitHeight:35; sideInset:9
        text:bar.narrow?"":"恢复指引";iconName:"info";quiet:true
        Accessible.name:bar.label("恢复指引")
        onClicked:bar.review.recovery()
        DarkTip {visible:parent.hovered;text:bar.label("恢复指引")}
    }
    GlassButton {
        objectName:"driverDevices"; enabled:!backend.busy; implicitHeight:35; sideInset:9
        text:"设备管理器";iconName:bar.narrow?"":"external";quiet:true
        onClicked:bar.review.devices()
        DarkTip {visible:parent.hovered;text:bar.label("在 Windows 中查看设备、更新或回退驱动。")}
    }
}
