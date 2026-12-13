import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "msiPage"
    spacing: 10
    readonly property var target: backend.msiTarget
    readonly property var result: backend.msiResult
    function label(text) { return appearance.localized(text || "", appearance.language) }
    function status(text) { return appearance.localizedReview(text || "", appearance.language) }

    component Caption: Text {
        color: appearance.palette.muted
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText
    }

    component Heading: Caption {
        color: appearance.palette.text
        font.pixelSize: Math.round(14 * appearance.fontScale)
        font.weight: Font.DemiBold
    }

    RowLayout {
        Layout.fillWidth: true
        Heading {text: page.label("MSI 诊断"); font.pixelSize: Math.round(18 * appearance.fontScale); Layout.fillWidth: true}
        GlassButton {
            objectName: "msiBack"; text: "返回"; quiet: true; implicitHeight: 34
            enabled: !backend.busy; onClicked: backend.closeMsi()
        }
        GlassButton {
            objectName: "msiRefresh"; text: "重新核对"; iconName: "refresh"; implicitHeight: 34
            enabled: !backend.busy && !backend.uninstallQueue.running; onClicked: backend.refreshMsi()
        }
    }

    RowLayout {
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10

        GlassPanel {
            Layout.preferredWidth: Math.min(260, Math.max(180, page.width * .28))
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10; spacing: 8
                TextField {
                    id: query
                    objectName: "msiSearch"
                    Layout.fillWidth: true; implicitHeight: 34
                    placeholderText: page.label("搜索软件或产品代码")
                    color: appearance.palette.text; placeholderTextColor: appearance.palette.muted
                    Accessible.name: placeholderText
                    leftPadding: 9; selectByMouse: true
                    background: Rectangle {
                        radius: 8; color: Qt.alpha(appearance.palette.overlay, .055)
                        border.color: query.activeFocus ? appearance.accentColor : Qt.alpha(appearance.palette.overlay,.18)
                    }
                }
                ListView {
                    id: products
                    objectName: "msiProductList"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; boundsBehavior: Flickable.StopAtBounds; spacing: 4
                    ScrollBar.vertical: ScrollBar {}
                    model: {
                        const needle=query.text.trim().toLowerCase()
                        return backend.msiApps.filter(app => !needle ||
                            [app.name, app.product, app.publisher].some(value => value.toLowerCase().includes(needle)))
                    }
                    delegate: ItemDelegate {
                        id: product
                        required property var modelData
                        objectName: "msiProduct-" + modelData.id
                        width: products.width - 6; height: Math.round(46 * appearance.fontScale)
                        leftPadding: 16; rightPadding: 7
                        readonly property bool selected: modelData.id === page.target.id
                        enabled: !backend.busy && !backend.uninstallQueue.running
                        Accessible.name: modelData.name + " · " + modelData.version
                        onClicked: backend.selectMsiTarget(modelData.id)
                        background: Item {
                            SelectionRow { anchors.fill: parent; visible: product.selected }
                            Rectangle { anchors.fill: parent; radius: 9; color: Qt.alpha(appearance.palette.overlay,.07)
                                        visible: !product.selected && (product.hovered || product.visualFocus) }
                        }
                        contentItem: RowLayout {
                            spacing: 7
                            Image {
                                id: icon; source: product.modelData.iconUrl; fillMode: Image.PreserveAspectFit
                                Layout.preferredWidth: 22; Layout.preferredHeight: 22
                                LineIcon {anchors.fill: parent; name: "file"; ink: appearance.palette.muted; visible: icon.status !== Image.Ready}
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 2
                                Heading { Layout.fillWidth: true; elide: Text.ElideRight; text: product.modelData.name }
                                Caption { Layout.fillWidth: true; elide: Text.ElideRight; text: product.modelData.version }
                            }
                        }
                        DarkTip { visible: product.hovered; text: product.modelData.name + "\n" + product.modelData.product }
                    }
                    Caption {
                        anchors.centerIn: parent; width: parent.width - 16
                        visible: products.count === 0; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: page.label(query.text ? "没有匹配的 MSI 产品" : "暂无 MSI 登记")
                    }
                }
            }
        }

        GlassPanel {
            Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 13; spacing: 8
                Heading {
                    objectName: "msiTargetName"
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    font.pixelSize: Math.round(18 * appearance.fontScale); elide: Text.ElideRight
                    text: page.target.name || page.label("选择要诊断的 MSI 软件")
                    HoverHandler { id: nameHover }
                    DarkTip { visible: nameHover.hovered && parent.truncated; text: parent.text }
                }
                Caption {
                    Layout.fillWidth: true; elide: Text.ElideMiddle; visible: !!page.target.id
                    text: [page.target.version, page.target.msiProduct].filter(Boolean).join(" · ")
                    HoverHandler { id: codeHover }
                    DarkTip { visible: codeHover.hovered && parent.truncated; text: parent.text }
                }
                Caption {
                    Layout.fillWidth: true; elide: Text.ElideRight
                    visible: !!page.result.installedName && page.result.installedName !== page.target.name
                    text: page.label("Installer 产品名称") + " · " + (page.result.installedName || "")
                    HoverHandler { id: installerHover }
                    DarkTip { visible: installerHover.hovered && parent.truncated; text: parent.text }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 6; visible: !!page.result.product
                    Layout.maximumHeight: implicitHeight
                    Repeater {
                        model: [{label:"安装状态",value:page.result.state}, {label:"安装范围",value:page.result.scope},
                                {label:"安装包缓存",value:page.result.cache}]
                        delegate: GlassPanel {
                            id: fact
                            required property var modelData
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            Layout.preferredWidth: fact.index === 1 ? 86 : 107
                            required property int index
                            Layout.fillHeight: true
                            implicitHeight: Math.max(57, factContent.implicitHeight + 16); radius: 8
                            ColumnLayout {
                                id: factContent
                                anchors.fill: parent; anchors.margins: 8; spacing: 3
                                Caption { text: page.label(fact.modelData.label); Layout.fillWidth: true; elide: Text.ElideRight }
                                Heading {
                                    objectName: "msiFact" + fact.index
                                    font.pixelSize: Math.round((page.width < 720 ? 13 : 14) * appearance.fontScale)
                                    text: page.label(fact.modelData.value)
                                    Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                }
                                Item { Layout.fillHeight: true }
                            }
                            HoverHandler {id: factHover}
                            DarkTip {visible: factHover.hovered && !!fact.modelData.value; text: page.label(fact.modelData.label) + " · " + page.label(fact.modelData.value)}
                        }
                    }
                }
                Caption {
                    Layout.fillWidth: true; elide: Text.ElideMiddle; visible: !!page.result.source
                    text: page.label("登记的安装源") + " · " + (page.result.source || "")
                    HoverHandler {id: sourceHover}
                    DarkTip {visible: sourceHover.hovered && parent.truncated; text: page.result.source || ""}
                }
                Caption {
                    objectName: "msiAvailability"
                    Layout.fillWidth: true; Layout.minimumWidth: 0; wrapMode: Text.Wrap
                    visible: !!page.result.message
                    text: page.status(page.result.message)
                }
                Heading {
                    Layout.fillWidth: true; visible: !!page.result.product
                    text: page.label("功能组件") + " · " + (page.result.features || []).length
                }
                Caption {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    visible: (page.result.features || []).length > 0 && !!page.result.featureStatus
                    text: page.status(page.result.featureStatus)
                }
                ListView {
                    id: features
                    objectName: "msiFeatureList"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    model: page.result.features || []; clip: true; boundsBehavior: Flickable.StopAtBounds; spacing: 4
                    ScrollBar.vertical: ScrollBar {}
                    delegate: GlassPanel {
                        id: componentRow
                        required property var modelData
                        width: features.width - 8; height: Math.round((modelData.parent ? 47 : 34) * appearance.fontScale); radius: 7
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 9; anchors.rightMargin: 9; spacing: 8
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 2
                                Caption { Layout.fillWidth: true; elide: Text.ElideRight; color: appearance.palette.text; text: componentRow.modelData.name }
                                Caption { Layout.fillWidth: true; elide: Text.ElideRight; visible: !!componentRow.modelData.parent; text: page.label("上级") + " · " + componentRow.modelData.parent }
                            }
                            Caption { Layout.maximumWidth: Math.floor(features.width * .45); elide: Text.ElideRight; text: page.status(componentRow.modelData.state) }
                        }
                        HoverHandler { id: featureHover }
                        DarkTip {
                            visible: featureHover.hovered
                            text: [componentRow.modelData.name, componentRow.modelData.parent, page.status(componentRow.modelData.state)].filter(Boolean).join("\n")
                        }
                    }
                    Caption {
                        width: parent.width - 12; anchors.centerIn: parent; visible: features.count === 0
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: backend.busy ? page.label("正在等待 Windows Installer…") : page.status(page.result.featureStatus) ||
                            page.label(page.target.id ? "点击「重新核对」读取最新登记。" : "从左侧选软件后，会显示安装状态和可读取的功能组件。")
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 6; visible: !!page.target.id
                    GlassButton {
                        objectName: "msiModify"; text: "修改…"; quiet: true; implicitHeight: 36
                        enabled: !backend.busy && !!page.result.canModify; onClicked: backend.runMsi("msi-modify")
                    }
                    GlassButton {
                        objectName: "msiRepair"; text: "修复…"; quiet: true; implicitHeight: 36
                        enabled: !backend.busy && !!page.result.canRepair; onClicked: backend.runMsi("msi-repair")
                    }
                    Item { Layout.fillWidth: true }
                    GlassButton {
                        objectName: "msiUninstall"; text: "使用 MSI 卸载…"; iconName: page.width < 740 ? "" : "trash"; primary: true; implicitHeight: 36
                        enabled: !backend.busy && !!page.result.canUninstall; onClicked: backend.runMsi("msi-uninstall")
                    }
                }
            }
        }
    }
}
