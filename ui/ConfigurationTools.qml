import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    readonly property var tools: backend.configuration
    readonly property bool compact: width < 780 * appearance.fontScale
    spacing: 10
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        component Tab: GlassButton {
            required property string section
            selected: page.tools.current===section
            quiet: !selected
            implicitHeight: 35
            sideInset: page.compact ? 8 : 14
            enabled: !backend.busy
            onClicked: page.tools.open(section)
        }
        Tab { objectName:"diagnosticPaths";section:"path";text:"环境变量" }
        Tab { objectName:"diagnosticNetwork";section:"network";text:"网络诊断"
              selected:page.tools.current==="network"||page.tools.current==="hosts" }
        Tab { objectName:"diagnosticPolicy";section:"policy";text:"隐私策略" }
        Tab { objectName:"diagnosticRepair";section:"repair";text:"修复指引" }
        Item { Layout.fillWidth:true;Layout.minimumWidth:0 }
        GlassButton {
            objectName:"diagnosticRefresh"
            implicitHeight:35;sideInset:11;iconName:"refresh"
            text:page.compact?"":"重新核对";quiet:true
            Accessible.name:appearance.localized("重新核对",appearance.language)
            enabled:!backend.busy&&!page.tools.active.loading
            visible:page.tools.current!=="repair"
            onClicked:page.tools.refresh()
            DarkTip { visible:parent.hovered;text:parent.Accessible.name+"  ·  F5" }
        }
    }
    Loader {
        active:page.tools.current==="path";visible:active
        Layout.fillWidth:true;Layout.fillHeight:true
        sourceComponent:PathReviewPage {}
    }
    Loader {
        active:page.tools.current==="network"||page.tools.current==="hosts";visible:active
        Layout.fillWidth:true;Layout.fillHeight:true
        sourceComponent:NetworkReviewPage {}
    }
    Loader {
        active:page.tools.current==="policy";visible:active
        Layout.fillWidth:true;Layout.fillHeight:true
        sourceComponent:PrivacyPolicyPage {}
    }
    Loader {
        active:page.tools.current==="repair";visible:active
        Layout.fillWidth:true;Layout.fillHeight:true
        sourceComponent:RepairGuidePage {}
    }
}
