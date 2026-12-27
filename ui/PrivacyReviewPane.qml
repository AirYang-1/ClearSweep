import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    objectName: "privacyReviewPane"
    readonly property var view: backend.privacyReview
    readonly property bool compact: width < 755 * appearance.fontScale
    readonly property bool browser: view.category !== "recent"
    readonly property bool office: view.source === "office"
    function label(key) { return appearance.localized(key || "",appearance.language) }
    function change(key) { backend.showPrivacy(view.source,key) }
    spacing: 9
    Connections {
        target: backend
        function onPrivacyChanged() {
            details.contentY = 0
            profiles.currentIndex = 0
        }
    }

    component Copy: Text {
        Layout.minimumWidth: 0; Layout.fillWidth: true
        font.pixelSize: Math.round(12 * appearance.fontScale)
        textFormat: Text.PlainText; wrapMode: Text.Wrap
        color: appearance.palette.muted
    }
    component Heading: Copy {
        font.pixelSize: Math.round(15 * appearance.fontScale); font.weight: Font.DemiBold
        color: appearance.palette.text
    }
    component Category: GlassButton {
        required property string key
        objectName: "privacyKind_" + key
        sideInset: page.compact ? 8 : 12
        implicitHeight: 34
        quiet: true; selectionRail: true
        enabled: !backend.busy
        selected: page.view.category === key
        onClicked: page.change(key)
    }
    RowLayout {
        spacing: 10
        StartupFilter {
            objectName: "privacySource"; itemPrefix: "privacyApp"
            model: page.view.sources; translateItems: false
            currentIndex: page.view.sourceIndex
            implicitWidth: Math.round(170 * appearance.fontScale)
            onActivated: index => backend.selectPrivacySource(index)
        }
        Copy {
            text: page.label("仅在本页显示，离开即清除")
            wrapMode: Text.NoWrap; elide: Text.ElideRight
            HoverHandler { id: captionHover }
            DarkTip { visible: captionHover.hovered && parent.truncated; text: parent.text }
        }
        GlassButton {
            objectName: "privacyPreview"
            text: page.view.reviewed ? "重新核对" : "预览统计范围"
            iconName: page.compact ? "" : "eye"; primary: true
            implicitHeight: 35; sideInset: 11
            visible: page.view.canReview
            enabled: !backend.busy
            onClicked: backend.reviewPrivacy()
            DarkTip { visible: parent.hovered; text: parent.displayLabel + "  ·  F5" }
        }
    }
    GlassTabBar {
        visible: page.browser
        Category { key: "cache"; text: "浏览器缓存" }
        Category { key: "history"; text: "浏览历史" }
        Category { key: "session"; text: "会话恢复" }
        Category { key: "signin"; text: "登录与站点" }
        Item { Layout.fillWidth: true }
    }
    Flickable {
        id: details
        objectName: "privacyScroll"
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true; boundsBehavior: Flickable.StopAtBounds
        contentWidth: width; contentHeight: body.implicitHeight
        ScrollBar.vertical: ScrollBar { width: 6 }
        GridLayout {
            id: body
            width: Math.max(0,details.width-10)
            columns: page.compact ? 1 : 2
            rowSpacing: 10; columnSpacing: 12
            GlassPanel {
                Layout.row: page.compact && (page.view.reviewed || page.view.warnings.length) ? 1 : 0
                Layout.column: 0; Layout.alignment: Qt.AlignTop
                Layout.fillWidth: true; Layout.preferredWidth: 46
                implicitHeight: about.implicitHeight + 32
                ColumnLayout {
                    id: about
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16
                    spacing: 11
                    RowLayout {
                        LineIcon { name: "eye"; ink: appearance.primaryForeground }
                        Heading {
                            objectName: "privacyTitle"
                            text: page.label(page.view.title)
                        }
                    }
                    Copy {
                        objectName: "privacyScope"
                        text: page.label(page.view.scope)
                        color: appearance.palette.text
                    }
                    Copy { visible: !!text; text: page.label(page.view.profileHint) }
                    Rectangle { Layout.fillWidth: true; height: 1; color: appearance.palette.line }
                    Copy {
                        objectName: "privacyImpact"; text: page.label(page.view.impact)
                        color: page.view.category === "cache" ? appearance.primaryForeground : appearance.palette.warning
                    }
                    Copy {
                        objectName: "privacyGuide"; text: page.label(page.view.guide)
                        color: appearance.palette.text
                    }
                    Flow {
                        Layout.fillWidth: true; spacing: 8
                        GlassButton {
                            objectName: "privacyHelp"
                            text: "官方说明"; iconName: "external"; implicitHeight: 34; sideInset: 9
                            enabled: !backend.busy; onClicked: backend.openPrivacyGuide()
                        }
                        GlassButton {
                            objectName: "recentSettings"
                            visible: page.view.source === "windows"
                            text: "开始菜单设置"; iconName: "settings"; implicitHeight: 34; sideInset: 9
                            enabled: !backend.busy; onClicked: backend.openRecentSettings()
                        }
                        GlassButton {
                            objectName: "privacyCachePage"
                            visible: page.view.category === "cache" && page.view.source !== "firefox"
                            text: "应用缓存"; iconName: "next"; implicitHeight: 34; sideInset: 9
                            enabled: !backend.busy; onClicked: backend.setSpaceSection(1)
                        }
                    }
                }
            }
            GlassPanel {
                Layout.row: page.compact && !page.view.reviewed && !page.view.warnings.length ? 1 : 0
                Layout.column: page.compact ? 0 : 1
                Layout.alignment: Qt.AlignTop
                Layout.fillWidth: true; Layout.preferredWidth: 54
                implicitHeight: stats.implicitHeight + 32
                ColumnLayout {
                    id: stats
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16
                    spacing: 10
                    RowLayout {
                        Heading {
                            objectName: "privacyResultHeading"
                            text: page.label(!page.view.canReview ? "在原应用中核对" : page.view.reviewed ? "本次统计" : "统计前确认")
                        }
                        StartupFilter {
                            id: profiles
                            objectName: "privacyProfiles"; itemPrefix: "privacyProfile"
                            translateItems: false
                            visible: page.browser && page.view.rows.length > 1
                            model: [page.label("全部配置档")].concat(page.view.rows.map(row=>row.name))
                            implicitWidth: Math.round(147 * appearance.fontScale)
                        }
                    }
                    Copy {
                        visible: page.view.canReview && !page.view.reviewed && !page.view.warnings.length
                        objectName: "privacyBefore"
                        text: page.label("先选应用和类别，再预览本次范围。确认后仅核对这一项，按 F5 也会再次确认。")
                        color: appearance.palette.text
                    }
                    Copy {
                        visible: !page.view.canReview
                        text: page.label("请保留需要的登录状态。清除密码与清除缓存是两个独立操作。")
                    }
                    Repeater {
                        model: page.view.warnings
                        Copy {
                            required property int index
                            required property string modelData
                            objectName: "privacyNotice" + index
                            text: page.label(modelData); color: appearance.palette.warning
                        }
                    }
                    Repeater {
                        model: page.view.rows
                        Rectangle {
                            id: record
                            required property int index
                            required property var modelData
                            objectName: "privacyRow" + index
                            visible: !profiles.visible || profiles.currentIndex <= 0 || profiles.currentIndex === index + 1
                            Layout.fillWidth: true
                            color: Qt.alpha(appearance.accentColor,rowHover.hovered ? .11 : .055)
                            Behavior on color { ColorAnimation { duration: Math.round(130*appearance.motionScale) } }
                            radius: 10; implicitHeight: lines.implicitHeight + 18
                            HoverHandler { id: rowHover }
                            ColumnLayout {
                                id: lines
                                anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                anchors.margins: 11; spacing: 4
                                RowLayout {
                                    Copy {
                                        objectName: "privacyName" + record.index
                                        text: page.view.source === "windows" ? page.label(record.modelData.name) : record.modelData.name
                                        font.weight: Font.DemiBold; font.pixelSize: Math.round(13 * appearance.fontScale)
                                        color: appearance.palette.text
                                    }
                                    Copy {
                                        objectName: "privacyMeasure" + record.index
                                        Layout.fillWidth: false
                                        text: page.office ? page.label("记录数") + "  " + record.modelData.count : record.modelData.size
                                        color: appearance.primaryForeground
                                        font.weight: Font.DemiBold; font.pixelSize: Math.round(13 * appearance.fontScale)
                                    }
                                }
                                Copy {
                                    objectName: "privacyState" + record.index
                                    text: page.label(record.modelData.state)
                                        + (page.office ? "" : "  ·  " + page.label("文件数") + " " + record.modelData.count)
                                        + (record.modelData.skipped ? "  ·  " + page.label("已跳过") + " " + record.modelData.skipped : "")
                                        + (record.modelData.limited ? "  ·  " + page.label("达到统计上限") : "")
                                    color: record.modelData.complete ? appearance.palette.muted : appearance.palette.warning
                                }
                            }
                        }
                    }
                    Copy { visible: page.view.canReview; text: page.label(page.view.notice) }
                }
            }
        }
    }
}
