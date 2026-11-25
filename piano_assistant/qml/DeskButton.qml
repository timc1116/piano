import QtQuick
import QtQuick.Controls

Button {
    id: b
    property bool primary: false
    property bool selected: false
    property string tip: text
    hoverEnabled: true
    implicitHeight: 36
    leftPadding: 13; rightPadding: 13
    font.pixelSize: 14
    ToolTip.visible: hovered && tip.length > 0
    ToolTip.delay: 650; ToolTip.text: tip
    contentItem: Text {
        text: b.text; font: b.font; horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
        color: !b.enabled ? "#b9b8ae" : b.primary ? "#17271f" : b.selected ? "#aae2bf" : "#eeeae0"
    }
    background: Rectangle {
        radius: 4
        color: !b.enabled ? "#363632" : b.primary ? (b.hovered ? "#bdeaca" : "#a0d9b4") :
               b.selected ? "#34473a" : b.hovered ? "#484842" : "#353530"
        border.width: b.visualFocus ? 2 : 0; border.color: "#b6e9c8"
    }
}