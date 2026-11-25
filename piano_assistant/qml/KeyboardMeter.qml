import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: editor
    required property var doc
    required property bool matched
    property bool lightTheme: false
    property bool reviewing: !!doc.beats
    property int selected: -1
    spacing: 3
    RowLayout {
        Button {
            visible: !editor.reviewing
            text: editor.matched ? qsTranslate("Piano","沿用 B 候选校对开头") : qsTranslate("Piano","按当前音频校对开头")
            onClicked: workspace.editKeyboardMeter("begin", 0, 0)
        }
        Label {
            visible: !editor.reviewing
            color: editor.lightTheme ? "#506359" : "#aab8c4"
            text: editor.matched ? qsTranslate("Piano","原录音 B 与本段时间轴已核对") : qsTranslate("Piano","旧拍点来源未匹配")
        }
        Label { visible: editor.reviewing; color: editor.lightTheme ? "#263b33" : "#c6d4dc"; text: qsTranslate("Piano","开头拍号") }
        ComboBox {
            visible: editor.reviewing
            model: [2,3,4,6]
            displayText: editor.reviewing ? editor.doc.meter + "/4" : ""
            delegate: ItemDelegate {
                required property int modelData
                width: parent.width
                text: modelData + "/4"
                contentItem: Text { text: parent.text; color: parent.palette.windowText; verticalAlignment: Text.AlignVCenter }
            }
            currentIndex: model.indexOf(editor.doc.meter)
            onActivated: (index) => workspace.editKeyboardMeter("meter", model[index], 0)
        }
        Button {
            visible: editor.reviewing
            text: qsTranslate("Piano","设为第一拍")
            enabled: editor.selected >= 0
            onClicked: workspace.editKeyboardMeter("first", editor.selected, 0)
        }
        Label {
            visible: editor.reviewing
            color: editor.lightTheme ? "#314e42" : "#ccd7de"
            text: editor.selected < 0 ? qsTranslate("Piano","点选拍线或左右拖动") :
                  qsTranslate("Piano","拍线 ") + (editor.selected+1) + "　" + (editor.doc.beats?.[editor.selected] ?? 0).toFixed(3) + qsTranslate("Piano"," 秒")
        }
    }
    Label {
        visible: editor.reviewing
        color: editor.lightTheme ? "#506359" : "#aab8c4"
        text: editor.reviewing ? qsTranslate("Piano","局部范围　") + editor.doc.range_seconds[0].toFixed(3) + "–" + editor.doc.range_seconds[1].toFixed(3) + qsTranslate("Piano"," 秒") : ""
    }
    Rectangle {
        id: rail
        Layout.fillWidth: true
        implicitHeight: 42
        visible: editor.reviewing
        color: editor.lightTheme ? "#e9eee7" : "#202c38"
        radius: 4
        property var times: editor.doc.beats || []
        property real startTime: Math.min(times[0] || 0, editor.doc.range_seconds?.[0] || 0)
        property real endTime: Math.max(times[times.length-1] || 1, editor.doc.range_seconds?.[1] || 1)
        function xFor(t) { return 12+(width-24)*(t-startTime)/(endTime-startTime) }
        Repeater {
            model: rail.times.length
            Item {
                id: handle
                required property int index
                property real t: rail.times[index] ?? 0
                property real preview: 0
                property bool bar: (editor.doc.bars || []).indexOf(index) >= 0
                x: rail.xFor(mouse.pressed ? preview : t)-width/2
                width: 22; height: rail.height
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: handle.bar ? 3 : 2; height: handle.bar ? 26 : 16
                    color: editor.selected === handle.index ? (editor.lightTheme ? "#986115" : "#ffe092") : handle.bar ? (editor.lightTheme ? "#226f5e" : "#78ddc0") : (editor.lightTheme ? "#71847a" : "#91a3b5")
                }
                Text {
                    anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
                    color: editor.lightTheme ? "#263b33" : "#d5e3eb"; font.pixelSize: 10
                    text: handle.bar ? "1" : ""
                }
                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    cursorShape: Qt.SizeHorCursor
                    property real offset: 0
                    property real originX: 0
                    onPressed: (event) => {
                        handle.preview = handle.t
                        editor.selected = handle.index
                        originX = mapToItem(rail,event.x,event.y).x
                        offset = originX-rail.xFor(handle.t)
                    }
                    onPositionChanged: (event) => {
                        if (!pressed) return
                        let x = mapToItem(rail,event.x,event.y).x
                        if (Math.abs(x-originX)<2) return
                        let t = rail.startTime + (x-offset-12)*(rail.endTime-rail.startTime)/(rail.width-24)
                        let low = handle.index ? rail.times[handle.index-1]+.025 : rail.startTime
                        let high = handle.index+1 < rail.times.length ? rail.times[handle.index+1]-.025 : rail.endTime
                        handle.preview = Math.max(low,Math.min(high,t))
                    }
                    onReleased: {
                        if (Math.abs(handle.preview-handle.t) > .0001)
                            workspace.editKeyboardMeter("move",handle.index,handle.preview)
                    }
                }
            }
        }
    }
}
