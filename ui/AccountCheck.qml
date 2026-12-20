import QtQuick
import QtQuick.Layouts

Window {
    id: gate
    objectName: "accountCheck"
    title: "ClearSweep"
    flags: Qt.Window | Qt.FramelessWindowHint
    color: "transparent"
    width: Math.min(584, Screen.desktopAvailableWidth - 32)
    height: content.implicitHeight + 52
    property string processName
    property string desktopName
    property bool different: false
    property bool retried: false
    signal retryRequested()
    function label(source) { return appearance.localized(source, appearance.language) }
    Shortcut { sequence: "Escape"; onActivated: gate.close() }
    GlassPanel {
        anchors.fill: parent
        border.color: Qt.alpha(appearance.accentColor, .38)
        Glow { width: 190; height: 130; opacity: .36; x: 6; y: 2 }
        DragHandler { target: null; onActiveChanged: if (active) gate.startSystemMove() }
    }
    component Copy: Text {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        color: appearance.palette.muted
        font.pixelSize: 13
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }
    component AccountRow: GridLayout {
        property string caption
        property string account
        columns: gate.width < 560 ? 1 : 2
        Layout.fillWidth: true
        rowSpacing: 3
        columnSpacing: 15
        Copy {
            Layout.preferredWidth: 111
            Layout.fillWidth: parent.columns === 1
            text: parent.caption
        }
        Copy {
            objectName: "accountValue"
            text: parent.account || gate.label("未确认")
            color: appearance.palette.text
            horizontalAlignment: parent.columns === 1 ? Text.AlignLeft : Text.AlignRight
        }
    }
    ColumnLayout {
        id: content
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 26 }
        spacing: 14
        RowLayout {
            spacing: 9
            LineIcon { name: "info"; ink: appearance.accentColor }
            Copy { text: "ClearSweep"; color: appearance.palette.text; font.weight: Font.DemiBold }
        }
        Copy {
            objectName: "accountHeading"
            text: gate.label(gate.different ? "运行账户与桌面账户不同" : "无法核对操作账户")
            color: appearance.palette.text
            font.pixelSize: 21
            font.weight: Font.DemiBold
        }
        Copy {
            text: gate.label(gate.different
                ? "请用登录桌面的账户重新打开。其他管理员凭据会切换用户目录和注册表。"
                : "请等待 Windows 桌面加载完成后重新核对。核对通过前不会加载清单或执行操作。")
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: rows.implicitHeight + 28
            radius: 12
            color: Qt.alpha(appearance.palette.overlay, .045)
            border.color: appearance.palette.line
            ColumnLayout {
                id: rows
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 15 }
                spacing: 12
                AccountRow { caption: gate.label("桌面账户"); account: gate.desktopName }
                AccountRow { caption: gate.label("运行账户"); account: gate.processName }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 4
            spacing: 10
            Copy {
                text: gate.retried ? gate.label("仍未通过核对") : ""
                color: appearance.palette.warning
                font.pixelSize: 12
            }
            GlassButton { objectName: "accountClose"; text: "关闭"; onClicked: gate.close() }
            GlassButton {
                objectName: "accountRetry"
                text: "重新核对"
                iconName: "refresh"
                primary: true
                focus: true
                onClicked: gate.retryRequested()
            }
        }
    }
}
