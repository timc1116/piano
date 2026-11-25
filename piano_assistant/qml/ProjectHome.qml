import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

Rectangle {
    id: home
    objectName: "projectHome"
    color: "#20201e"
    signal openFile(string oldPath)
    signal continueProject(string path)
    signal importRecording()
    signal settings()
    signal resume()
    property var rows: workspace.recentProjects
    property var latest: rows[0] || null
    function shortLocation(row) {
        const parts = row.path.split(/[\\/]/)
        const peers = rows.filter(other => other.title === row.title && other.path !== row.path)
        let size = 2
        while (size < parts.length && peers.some(other =>
            other.path.split(/[\\/]/).slice(-size).join("/") === parts.slice(-size).join("/")))
            ++size
        const suffix = parts.slice(-size)
        return suffix.pop() + (suffix.length ? "  ·  " + suffix.join("/") : "")
    }
    enabled: !workspace.state.busy
    component Caption: Label { color: "#b4b2a7"; font.pixelSize: 13; elide: Text.ElideRight }
    ColumnLayout {
        anchors.fill: parent; anchors.leftMargin: Math.max(30,home.width*.065); anchors.rightMargin: anchors.leftMargin
        anchors.topMargin: 22; anchors.bottomMargin: 18; spacing: 12
        RowLayout {
            Label { text: "Piano"; color: "#eeeae1"; font.pixelSize: 26; font.weight: Font.DemiBold }
            Caption { text: qsTranslate("Piano","  /  音乐工作台") }
            Item { Layout.fillWidth: true }
            DeskButton { text: qsTranslate("Piano","设置"); onClicked: home.settings() }
            DeskButton { visible: workspace.state.loaded; text: qsTranslate("Piano","返回当前工程"); onClicked: home.resume() }
            DeskButton { text: qsTranslate("Piano","导入录音"); onClicked: home.importRecording() }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: "#484741" }
        Label { text: qsTranslate("Piano","项目库"); color: "#f3efe5"; font.pixelSize: 36; font.weight: Font.DemiBold; Layout.topMargin: 10 }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: Math.min(186,home.height*.28); color: "#30312c"; radius: 5; clip: true
            Row {
                anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom; spacing: 2
                Repeater { model: Math.floor(home.width/104)
                    Rectangle {
                        required property int index
                        width: 25; height: parent.height; color: "#44453d"
                        Rectangle { visible: ![2,6].includes(index%7); anchors.right: parent.right; width: 11; height: parent.height*.61; color: "#292a25" }
                    }
                }
            }
            ColumnLayout {
                anchors.left: parent.left; anchors.leftMargin: 24; anchors.verticalCenter: parent.verticalCenter; width: parent.width*.66; spacing: 8
                Caption { text: home.latest ? qsTranslate("Piano","上次打开") : qsTranslate("Piano","本机项目") }
                Label { text: home.latest ? home.latest.title : qsTranslate("Piano","打开你的第一个工程"); color: "#f3efe5"; font.pixelSize: 26; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                DeskButton {
                    primary: true; text: !home.latest ? qsTranslate("Piano","打开项目…") : home.latest.available ? qsTranslate("Piano","继续上次项目  →") : qsTranslate("Piano","重新定位上次项目…")
                    onClicked: home.latest && home.latest.available ? home.continueProject(home.latest.path) : home.openFile(home.latest?.path || "")
                }
            }
        }
        RowLayout {
            Layout.topMargin: 8
            Label { text: qsTranslate("Piano","最近项目"); color: "#eeebe1"; font.pixelSize: 19 }
            Item { Layout.fillWidth: true }
            DeskButton { visible: !!home.rows.length; text: qsTranslate("Piano","打开其他项目…"); onClicked: home.openFile("") }
        }
        Caption { visible: !home.rows.length; text: qsTranslate("Piano","打开或另存工程后，会在这里留下记录。") }
        ListView {
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; model: home.rows
            ScrollBar.vertical: ScrollBar {}
            delegate: Item {
                required property var modelData
                width: ListView.view.width; height: 64
                Rectangle { width: parent.width; height: 1; color: "#41403b" }
                RowLayout {
                    anchors.fill: parent; anchors.rightMargin: 12
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Label { text: modelData.title; color: "#eeeae0"; font.pixelSize: 16; Layout.fillWidth: true; elide: Text.ElideRight }
                        Caption { text: (modelData.available ? "" : qsTranslate("Piano","文件已移走  ·  ")) + home.shortLocation(modelData); Layout.fillWidth: true; elide: Text.ElideMiddle }
                        HoverHandler { id: hover }
                        ToolTip.visible: hover.hovered; ToolTip.text: modelData.path
                    }
                    Caption { text: modelData.time.slice(0,16).replace("T"," "); font.family: "Consolas" }
                    DeskButton { text: modelData.available ? qsTranslate("Piano","打开") : qsTranslate("Piano","重新定位"); tip: modelData.path; onClicked: modelData.available ? home.continueProject(modelData.path) : home.openFile(modelData.path) }
                    DeskButton { visible: !modelData.available; text: qsTranslate("Piano","从列表移除"); onClicked: workspace.forgetProject(modelData.path) }
                }
            }
        }
    }
}