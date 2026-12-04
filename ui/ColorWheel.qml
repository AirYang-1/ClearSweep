import QtQuick

FocusScope {
    id: wheel
    implicitWidth: 216
    implicitHeight: 216
    activeFocusOnTab: true

    property real hue: 0
    property real saturation: 1
    property real brightness: 1
    readonly property real radius: Math.max(1, Math.min(width, height) / 2 - 9)
    readonly property real angle: 2 * Math.PI * hue

    signal colorMoved(real hue, real saturation)

    Accessible.role: Accessible.Dial
    Accessible.name: appearance.localized("色盘", appearance.language)
    Accessible.description: appearance.localized("左右调节色相，上下调节饱和度", appearance.language)

    function distance(x, y) {
        return Math.hypot(x - width / 2, y - height / 2)
    }

    function pick(x, y) {
        const length = distance(x, y)
        const direction = Math.atan2(y - height / 2, x - width / 2)
        colorMoved(length < 1 ? hue : (direction / (2 * Math.PI) + 1) % 1,
                   length < 1 ? 0 : Math.min(1, length / radius))
    }

    Keys.onLeftPressed: colorMoved((hue + 1 - 1 / 72) % 1, saturation)
    Keys.onRightPressed: colorMoved((hue + 1 / 72) % 1, saturation)
    Keys.onUpPressed: colorMoved(hue, Math.min(1, saturation + .04))
    Keys.onDownPressed: colorMoved(hue, Math.max(0, saturation - .04))

    Canvas {
        anchors.fill: parent
        antialiasing: true
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            const x = width / 2
            const y = height / 2
            const spectrum = ctx.createConicalGradient(x, y, 0)
            // The canvas gradient advances counterclockwise, while pointer angles increase clockwise.
            for (let stop = 0; stop <= 6; stop++)
                spectrum.addColorStop(1 - stop / 6, Qt.hsva((stop % 6) / 6, 1, 1, 1))

            ctx.clearRect(0, 0, width, height)
            ctx.beginPath()
            ctx.arc(x, y, wheel.radius + 3, 0, 2 * Math.PI)
            ctx.fillStyle = spectrum
            ctx.fill()

            const neutral = ctx.createRadialGradient(x, y, 0, x, y, wheel.radius)
            neutral.addColorStop(0, "white")
            neutral.addColorStop(1, Qt.rgba(1, 1, 1, 0))
            ctx.fillStyle = neutral
            ctx.fill()
        }
    }

    Rectangle {
        anchors.centerIn: parent
        width: wheel.radius * 2
        height: width
        radius: width / 2
        color: Qt.rgba(0, 0, 0, 1 - wheel.brightness)
    }

    Rectangle {
        anchors.centerIn: parent
        width: (wheel.radius + 5) * 2
        height: width
        radius: width / 2
        color: "transparent"
        border.color: Qt.alpha(appearance.palette.focus, wheel.activeFocus ? .55 : .18)
    }

    Rectangle {
        width: 16
        height: width
        radius: width / 2
        x: wheel.width / 2 + Math.cos(wheel.angle) * wheel.radius * wheel.saturation - width / 2
        y: wheel.height / 2 + Math.sin(wheel.angle) * wheel.radius * wheel.saturation - height / 2
        color: Qt.hsva(wheel.hue, wheel.saturation, wheel.brightness, 1)
        border.color: "#FFFFFF"
        border.width: 2
        scale: pointer.pressed ? 1 + .18 * appearance.motionScale : 1
        Behavior on scale {
            enabled: appearance.motionScale > 0
            NumberAnimation { duration: Math.round(120 * appearance.motionScale); easing.type: Easing.OutCubic }
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: -1
            radius: width / 2
            color: "transparent"
            border.color: "#B0000000"
        }
    }

    MouseArea {
        id: pointer
        anchors.fill: parent
        hoverEnabled: true
        preventStealing: true
        cursorShape: pressed || wheel.distance(mouseX, mouseY) <= wheel.radius + 3 ? Qt.CrossCursor : Qt.ArrowCursor
        onPressed: mouse => {
            if (wheel.distance(mouse.x, mouse.y) > wheel.radius + 3) {
                mouse.accepted = false
                return
            }
            wheel.forceActiveFocus(Qt.MouseFocusReason)
            wheel.pick(mouse.x, mouse.y)
        }
        onPositionChanged: mouse => {
            if (pressed)
                wheel.pick(mouse.x, mouse.y)
        }
    }
}
