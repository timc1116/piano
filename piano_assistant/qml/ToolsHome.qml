import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: home
    objectName: "toolsHome"
    required property var tools
    signal openTool(string route)
    clip: true
    contentWidth: availableWidth

    ColumnLayout {
        width: home.availableWidth
        spacing: 14
        Label {
            Layout.fillWidth: true; Layout.margins: 20; Layout.bottomMargin: 0
            text: qsTranslate("Piano","工具")
            color: "#1e2724"; font.pixelSize: 28; font.weight: Font.DemiBold
        }
        GridLayout {
            id: grid
            Layout.fillWidth: true; Layout.margins: 20; Layout.topMargin: 0
            columns: home.availableWidth < 950 ? 2 : 3
            columnSpacing: 12; rowSpacing: 10; uniformCellWidths: true
            Repeater {
                model: home.tools
                delegate: StudioButton {
                    id: entry
                    required property var modelData
                    required property int index
                    objectName: "toolEntry" + index
                    text: qsTranslate("Piano",modelData.label)
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    implicitHeight: 56
                    background: Rectangle {
                        radius: 5
                        color: entry.down ? "#dae8de" : entry.hovered ? "#e1e5dd" : "#fdfaf3"
                        border.color: entry.visualFocus ? "#12806e" : "#d5d9cf"
                        border.width: entry.visualFocus ? 2 : 1
                    }
                    onClicked: home.openTool(modelData.route)
                }
            }
        }
    }
}
