import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id:page
    property string colorError:""
    RowLayout {
        anchors.fill:parent;spacing:20
        ScrollView {
            id:scroller;objectName:"appearanceSettingsScroll"
            Layout.fillWidth:true;Layout.fillHeight:true;clip:true
            ScrollBar.horizontal.policy:ScrollBar.AlwaysOff
            ColumnLayout {
                width:scroller.availableWidth-12;spacing:20
                RowLayout {
                    Layout.fillWidth:true
                    ColumnLayout {spacing:5;Text {text:appearance.localized("主题预设", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(19 * appearance.fontScale);font.weight:Font.DemiBold} Text {text:appearance.localized("选择一套基调，再自由调整光效。", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}}
                    Item {Layout.fillWidth:true}
                    GlassButton {objectName:"restoreAppearance";text:appearance.localized("恢复默认", appearance.language);quiet:true;onClicked:appearance.reset()}
                }
                GridLayout {
                    columns:3;rowSpacing:10;columnSpacing:10;Layout.fillWidth:true
                    Repeater {
                        model:appearance.themes
                        delegate:Rectangle {
                            id:themeCard
                            required property var modelData
                            objectName:"theme-"+modelData.id
                            Layout.fillWidth:true;implicitHeight:111;radius:15
                            color:modelData.panel
                            border.width:appearance.themeId===modelData.id?2:1
                            border.color:appearance.themeId===modelData.id?modelData.accent:"#28FFFFFF"
                            Rectangle {x:12;y:12;width:parent.width-24;height:31;radius:7;color:modelData.background;Rectangle {x:7;y:7;width:22;height:17;radius:5;color:Qt.alpha(themeCard.modelData.accent,.4)} Rectangle {x:36;y:9;width:parent.width-47;height:3;radius:2;color:Qt.alpha(themeCard.modelData.accent,.7)} Rectangle {x:36;y:18;width:parent.width-65;height:3;radius:2;color:"#46505B"}}
                            Text {x:13;y:53;text:modelData.name;color:"#F0ECF6";font.pixelSize:Math.round(14 * appearance.fontScale);font.weight:Font.DemiBold}
                            Text {x:13;y:78;width:parent.width-25;text:modelData.description;color:"#B9B2C3";font.pixelSize:Math.round(11 * appearance.fontScale);elide:Text.ElideRight}
                            LineIcon {anchors.right:parent.right;anchors.rightMargin:12;y:53;width:17;height:17;name:"check";ink:modelData.accent;visible:appearance.themeId===modelData.id}
                            MouseArea {anchors.fill:parent;cursorShape:Qt.PointingHandCursor;onClicked:appearance.selectTheme(themeCard.modelData.id)}
                            Accessible.role:Accessible.RadioButton;Accessible.name:modelData.name;Accessible.checked:appearance.themeId===modelData.id
                        }
                    }
                }
                GlassPanel {
                    Layout.fillWidth:true;implicitHeight:330
                    ColumnLayout {
                        anchors.fill:parent;anchors.margins:20;spacing:12
                        Text {text:appearance.localized("透明与光效", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold}
                        RowLayout {Layout.fillWidth:true;Text {text:appearance.localized("窗口不透明度", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true} Text {text:Math.round(appearance.windowOpacity*100)+"%";color:appearance.accentColor;font.pixelSize:Math.round(13 * appearance.fontScale)}}
                        GlassSlider {objectName:"windowOpacitySlider";Layout.fillWidth:true;from:.75;to:1;value:appearance.windowOpacity;onMoved:appearance.setOption("windowOpacity",value)}
                        RowLayout {Layout.fillWidth:true;Text {text:appearance.localized("玻璃面板浓度", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true} Text {text:Math.round(appearance.glassOpacity*100)+"%";color:appearance.accentColor;font.pixelSize:Math.round(13 * appearance.fontScale)}}
                        GlassSlider {objectName:"glassOpacitySlider";Layout.fillWidth:true;from:.65;to:1;value:appearance.glassOpacity;onMoved:appearance.setOption("glassOpacity",value)}
                        RowLayout {Layout.fillWidth:true;Text {text:appearance.localized("光效强度", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true} Text {text:Math.round(appearance.glowStrength*100)+"%";color:appearance.accentColor;font.pixelSize:Math.round(13 * appearance.fontScale)}}
                        GlassSlider {objectName:"glowStrengthSlider";Layout.fillWidth:true;value:appearance.glowStrength;onMoved:appearance.setOption("glowStrength",value)}
                        RowLayout {
                            Layout.fillWidth:true
                            Text {text:appearance.localized("光效颜色", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true}
                            Rectangle {objectName:"accentColorSwatch";width:24;height:24;radius:12;color:appearance.accentColor;border.color:"#88FFFFFF";TapHandler {onTapped:colorPicker.open()} HoverHandler {id:colorHover;cursorShape:Qt.PointingHandCursor} DarkTip {visible:colorHover.hovered;text:appearance.localized("选择光效颜色", appearance.language)}}
                            TextField {
                                id:colorInput;objectName:"accentColorInput";text:appearance.accentColor;Layout.preferredWidth:112;implicitHeight:34
                                maximumLength:7;color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);selectByMouse:true
                                background:Rectangle {radius:8;color:"#50101014";border.color:colorInput.activeFocus?appearance.accentColor:"#3BFFFFFF"}
                                onEditingFinished:{page.colorError=appearance.setOption("accentColor",text)?"":"请输入 #RRGGBB 格式";if(page.colorError)text=appearance.accentColor}
                            }
                        }
                        Text {visible:page.colorError!=="";text:page.colorError;color:"#F1BC8A";font.pixelSize:Math.round(12 * appearance.fontScale)}
                    }
                }
                GlassPanel {
                    objectName:"interfaceOptionsPanel"
                    Layout.fillWidth:true;implicitHeight:optionsLayout.implicitHeight+40
                    ColumnLayout {
                        id:optionsLayout
                        anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:20;spacing:0
                        Text {text:appearance.localized("界面选项", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold;Layout.bottomMargin:8}
                        SettingsToggleRow {objectName:"motionSettingRow";Layout.fillWidth:true;title:appearance.localized("界面动效", appearance.language);description:appearance.localized("悬停光晕、点击反馈与页面过渡", appearance.language);switchName:"animationsSwitch";checked:appearance.animationsEnabled;onToggled:function(value){appearance.setOption("animationsEnabled",value)}}
                        Rectangle {Layout.fillWidth:true;implicitHeight:1;color:"#16FFFFFF"}
                        SettingsToggleRow {objectName:"softLightSettingRow";Layout.fillWidth:true;title:appearance.localized("玻璃柔光", appearance.language);description:appearance.localized("柔和的面板高光与玻璃层次", appearance.language);switchName:"softLightSwitch";checked:appearance.backdropEnabled;onToggled:function(value){appearance.setOption("backdropEnabled",value)}}
                        Rectangle {Layout.fillWidth:true;implicitHeight:1;color:"#16FFFFFF"}
                        SettingsToggleRow {objectName:"compactSettingRow";Layout.fillWidth:true;title:appearance.localized("紧凑列表", appearance.language);description:appearance.localized("缩小行间距，每屏显示更多软件", appearance.language);switchName:"compactRowsSwitch";checked:appearance.compactRows;onToggled:function(value){appearance.setOption("compactRows",value)}}
                    }
                }
                GlassPanel {
                    Layout.fillWidth:true;implicitHeight:extraLayout.implicitHeight+36
                    ColumnLayout {
                        id:extraLayout
                        anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;anchors.margins:18;spacing:12
                        Text {text:appearance.localized("字体与壁纸", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold}
                        RowLayout {
                            Layout.fillWidth:true
                            Text {text:appearance.localized("界面语言", appearance.language);color:appearance.palette.text}
                            Item {Layout.fillWidth:true}
                            GlassButton {text:appearance.localized("简体", appearance.language);selected:appearance.language==="zh-CN";implicitHeight:34;onClicked:appearance.setOption("language","zh-CN")}
                            GlassButton {text:appearance.localized("繁體", appearance.language);selected:appearance.language==="zh-TW";implicitHeight:34;onClicked:appearance.setOption("language","zh-TW")}
                        }
                        RowLayout {
                            Layout.fillWidth:true
                            Text {text:appearance.localized("字体大小", appearance.language);color:appearance.palette.text}
                            GlassSlider {Layout.fillWidth:true;from:.9;to:1.15;stepSize:.05;value:appearance.fontScale;onMoved:appearance.setOption("fontScale",value)}
                            Text {text:Math.round(appearance.fontScale*100)+"%";color:appearance.accentColor}
                        }
                        RowLayout {
                            Layout.fillWidth:true
                            GlassButton {text:appearance.localized("选择壁纸", appearance.language);iconName:"folder";onClicked:appearance.chooseWallpaper()}
                            GlassButton {text:appearance.localized("移除壁纸", appearance.language);quiet:true;enabled:!!appearance.wallpaperSource;onClicked:appearance.setOption("wallpaper","")}
                            Item {Layout.fillWidth:true}
                        }
                        Flow {
                            visible:!!appearance.wallpaperSource;Layout.fillWidth:true;spacing:5
                            Repeater {
                                model:["填充","完整显示","原始大小"]
                                delegate:GlassButton {
                                    required property string modelData
                                    required property int index
                                    text:modelData;selected:appearance.wallpaperMode===index;implicitHeight:32
                                    onClicked:appearance.setOption("wallpaperMode",index)
                                }
                            }
                        }
                        RowLayout {
                            visible:!!appearance.wallpaperSource;Layout.fillWidth:true
                            Text {text:appearance.localized("壁纸强度", appearance.language);color:appearance.palette.text}
                            GlassSlider {Layout.fillWidth:true;from:0;to:.55;value:appearance.wallpaperStrength;onMoved:appearance.setOption("wallpaperStrength",value)}
                        }
                    }
                }
                RowLayout {Layout.fillWidth:true;GlassButton {text:appearance.localized("导入主题", appearance.language);iconName:"folder";onClicked:appearance.importTheme()} GlassButton {text:appearance.localized("导出主题", appearance.language);iconName:"export";onClicked:appearance.exportTheme()} Item {Layout.fillWidth:true}}
                GlassButton {text:appearance.localized("校验官方 EXE…", appearance.language);iconName:"check";enabled:!backend.busy;onClicked:backend.verifyDownload()}
                Item {implicitHeight:12}
            }
        }
        ColumnLayout {
            Layout.preferredWidth:270;Layout.fillHeight:true;spacing:12
            GlassPanel {
                Layout.fillWidth:true;implicitHeight:330
                ColumnLayout {
                    anchors.fill:parent;anchors.margins:22;spacing:15
                    Text {text:appearance.localized("实时预览", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold}
                    Text {text:appearance.localized("把鼠标移到按钮上，看看新的光效。", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale);wrapMode:Text.Wrap;Layout.fillWidth:true}
                    Item {Layout.fillHeight:true}
                    GlassButton {objectName:"appearancePreviewButton";text:appearance.localized("预览按钮", appearance.language);iconName:"sparkles";primary:true;Layout.fillWidth:true}
                    GlassButton {text:appearance.localized("选中状态", appearance.language);iconName:"apps";selected:true;alignLeft:true;Layout.fillWidth:true}
                    GlassButton {text:appearance.localized("普通按钮", appearance.language);iconName:"folder";Layout.fillWidth:true}
                    Item {Layout.fillHeight:true}
                }
            }
            Text {text:appearance.localized("设置即时生效并自动保存。窗口大小和位置也会在下次打开时恢复。", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale);wrapMode:Text.Wrap;Layout.fillWidth:true;lineHeight:1.5}
            Item {Layout.fillHeight:true}
        }
    }
    Connections {target:appearance;function onChanged(){if(!colorInput.activeFocus)colorInput.text=appearance.accentColor}}
    Popup {
        id:colorPicker;objectName:"accentColorPicker"
        parent:Overlay.overlay;anchors.centerIn:parent;width:300;height:367;padding:20
        property real hue:.76;property real saturation:.58;property real brightness:.95
        function updateColor(){appearance.setOption("accentColor",Qt.hsva(hue,saturation,brightness,1).toString())}
        onOpened:{var c=Qt.color(appearance.accentColor);hue=c.hsvHue<0?.76:c.hsvHue;saturation=c.hsvSaturation;brightness=c.hsvValue}
        closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
        background:Rectangle {radius:20;color:appearance.palette.panel;border.color:Qt.alpha(appearance.accentColor,.45)}
        contentItem:ColumnLayout {
            spacing:10
            Text {text:appearance.localized("光效颜色", appearance.language);color:appearance.palette.text;font.pixelSize:Math.round(17 * appearance.fontScale);font.weight:Font.DemiBold}
            RowLayout {Layout.fillWidth:true;spacing:7;Repeater {model:["#B66BFF","#76BAFF","#6BDCC0","#E9B76D","#ED95BC","#C2CAD8"];delegate:Rectangle {required property string modelData;Layout.fillWidth:true;implicitHeight:25;radius:8;color:modelData;TapHandler {onTapped:{appearance.setOption("accentColor",parent.modelData);var c=Qt.color(parent.modelData);colorPicker.hue=c.hsvHue;colorPicker.saturation=c.hsvSaturation;colorPicker.brightness=c.hsvValue}}}}}
            Text {text:appearance.localized("色相", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {objectName:"hueSlider";Layout.fillWidth:true;value:colorPicker.hue;onMoved:{colorPicker.hue=value;colorPicker.updateColor()}}
            Text {text:appearance.localized("饱和度", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {Layout.fillWidth:true;value:colorPicker.saturation;onMoved:{colorPicker.saturation=value;colorPicker.updateColor()}}
            Text {text:appearance.localized("亮度", appearance.language);color:appearance.palette.muted;font.pixelSize:Math.round(12 * appearance.fontScale)}
            GlassSlider {Layout.fillWidth:true;value:colorPicker.brightness;onMoved:{colorPicker.brightness=value;colorPicker.updateColor()}}
            RowLayout {Layout.fillWidth:true;Rectangle {width:27;height:27;radius:9;color:appearance.accentColor;border.color:"#66FFFFFF"} Text {text:appearance.accentColor;color:appearance.palette.text;font.pixelSize:Math.round(13 * appearance.fontScale);Layout.fillWidth:true} GlassButton {text:appearance.localized("完成", appearance.language);onClicked:colorPicker.close()}}
        }
    }
}
