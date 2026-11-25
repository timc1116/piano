import QtQuick
import QtQuick.Controls

Button {
    id: control
    property bool marked: false
    property bool outline: false
    property string tip: ""
    implicitWidth: contentItem.implicitWidth + 20
    implicitHeight: 35
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    ToolTip.visible: hovered && tip.length > 0
    ToolTip.text: tip
    ToolTip.delay: 600
    contentItem: Text {
        text: control.text; font.pixelSize: 15
        font.weight: control.marked ? Font.DemiBold : Font.Medium
        verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
        color: !control.enabled ? "#5b5e58" : control.marked ? "#ffffff" : "#20352f"
    }
    background: Rectangle {
        radius: 3
        color: !control.enabled && control.marked ? "#e3e3db" : control.marked ? "#154d43" : control.down ? "#d5ded8" : control.hovered ? "#e1e5dd" : "transparent"
        border.width: control.visualFocus ? 2 : control.outline ? 1 : 0
        border.color: control.visualFocus ? "#12806e" : "#48665a"
    }
}