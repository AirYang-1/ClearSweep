import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    readonly property string scanText: ["扫描","扫描应用缓存","扫描临时文件","扫描模型"][backend.spaceSection]
    spacing: 12
    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: backend.spaceSection===2 ? "审阅七天未修改的用户临时文件、DirectX 缓存与缩略图"
                : backend.spaceSection===3 ? "查看 Ollama、Hugging Face 和默认 ComfyUI 模型位置"
                : "可重建缓存 · 关闭相关应用后可选\n聊天数据与附件 · 仅供查看占用"
            color: appearance.palette.muted
            font.pixelSize: Math.round(13 * appearance.fontScale)
            lineHeight: 1.3
        }
        GlassButton {
            visible:backend.spaceSection!==2
            text:appearance.localized("另选目录", appearance.language)
            iconName:"folder"
            quiet:true
            enabled:!backend.busy
            onClicked:backend.chooseCacheRoot()
        }
        GlassButton {
            objectName: "cacheScanAction"
            text: backend.busy ? "处理中…" : page.scanText
            iconName: "refresh"
            primary: true
            enabled: !backend.busy
            onClicked: backend.scanCaches()
        }
    }
    GlassPanel {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: cacheList
            objectName: "appCacheList"
            anchors.fill: parent
            anchors.margins: 7
            clip: true
            spacing: 4
            model: backend.caches
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                width: ListView.view.width - 7
                height: 76
                radius: 10
                color: "#0AFFFFFF"
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 11
                    CheckBox {
                        id: selectedCache
                        enabled: entry.modelData.canClean && !backend.busy
                        checked: entry.modelData.selected
                        onClicked: backend.toggleCache(entry.index, checked)
                        indicator: Rectangle {
                            implicitWidth: 20; implicitHeight: 20; radius: 6
                            color: selectedCache.checked ? Qt.alpha(appearance.accentColor, .4) : "#19FFFFFF"
                            border.color: selectedCache.enabled ? appearance.accentColor : "#514C5B"
                            LineIcon {name:"check";visible:selectedCache.checked;anchors.centerIn:parent;width:13;height:13}
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        Text {
                            Layout.fillWidth: true
                            text: entry.modelData.app + " · " + entry.modelData.type
                            color: appearance.palette.text
                            font.pixelSize: Math.round(14 * appearance.fontScale)
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                        Text {
                            Layout.fillWidth: true
                            text: entry.modelData.reason
                            color: entry.modelData.canClean ? "#71D9B0" : appearance.palette.muted
                            font.pixelSize: Math.round(12 * appearance.fontScale)
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                        }
                        Text {
                            Layout.fillWidth: true
                            text: entry.modelData.path
                            color: appearance.palette.muted
                            font.pixelSize: Math.round(11 * appearance.fontScale)
                            elide: Text.ElideMiddle
                            textFormat: Text.PlainText
                        }
                    }
                    Text {
                        Layout.preferredWidth: 85
                        text: entry.modelData.size
                        horizontalAlignment: Text.AlignRight
                        color: appearance.palette.text
                    }
                    GlassButton {
                        iconName:"info";implicitWidth:29;quiet:true
                        onClicked:backend.explainResult("缓存或存储项", entry.modelData.canClean
                            ?"该项目已通过候选规则，仍需确认是否需要保留。":"该项目可以查看占用，当前不可清理。")
                        DarkTip {visible:parent.hovered;text:appearance.localized("解释此项", appearance.language)}
                    }
                    GlassButton {
                        text: appearance.localized("查看占用", appearance.language)
                        iconName: "disk"
                        quiet: true
                        enabled: entry.modelData.canBrowse && !backend.space.busy && !backend.busy
                        onClicked: backend.inspectCacheSpace(entry.index)
                    }
                }
                HoverHandler { id: hover }
                DarkTip { visible: hover.hovered; text: entry.modelData.path }
            }
            Text {
                anchors.centerIn: parent
                visible: !cacheList.count&&!backend.scanActive&&!backend.cacheInterruption
                width: parent.width - 20
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: backend.busy ? "正在核验项目…" :
                    backend.cachesScanned ? "未发现支持的项目" : "点击「" + page.scanText + "」开始"
                color: appearance.palette.muted
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Text {
            Layout.fillWidth:true
            elide:Text.ElideRight
            text: appearance.localized("已选 ", appearance.language) + backend.cacheCount + " 项 · " + backend.cacheSize
            color: appearance.palette.muted
        }
        GlassButton {
            text: appearance.localized("移入回收站…", appearance.language)
            iconName: "trash"
            enabled: backend.cacheCount > 0 && !backend.busy
            onClicked: backend.recycleCaches()
        }
    }
}
