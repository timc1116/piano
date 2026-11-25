import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: form
    required property string page
    required property string topic
    required property var session
    required property var bridge
    spacing: 8
    visible: ["续写请求", "候选生成", "多轨编配", "成品版本", "总谱与分谱", "A/B 试听",
              "高潮范围", "旋律保护", "节拍与拍号"].indexOf(topic) >= 0
    component Caption: Label { color: "#aebdca"; font.pixelSize: 13 }
    ColumnLayout {
        id: brief; Layout.fillWidth: true
        visible: form.topic === "续写请求" || form.topic === "候选生成"
        Caption { text: qsTranslate("Piano","创作意图 · 仅本次预览") }
        Repeater {
          model: ["续写请求", "候选生成"]
          TextArea {
            id: draft
            required property string modelData
            objectName: "brief-" + modelData
            visible: form.topic === modelData
            Layout.fillWidth: true; implicitHeight: 74; wrapMode: TextEdit.Wrap
            Connections { target: form.bridge; function onProjectOpened() { draft.clear() } }
            Accessible.name: qsTranslate("Piano","创作意图，仅本次预览")
            placeholderText: qsTranslate("Piano","写下希望保留的动机或发展的方向…")
            color: "#e1eaf0"; placeholderTextColor: "#91a1b0"; selectionColor: "#487f73"
            background: Rectangle { radius: 6; color: "#141e28"; border.color: parent.activeFocus ? "#78ddc0" : "#425262" }
          }
        }
    }
    RowLayout {
        id: comparison; Layout.fillWidth: true
        visible: form.topic === "A/B 试听"
        Repeater {
            model: ["A　基准版本", "B　候选版本"]
            Rectangle {
                required property string modelData
                Layout.fillWidth: true; implicitHeight: 66
                color: "#15212a"; radius: 7; border.color: "#384955"
                Column {
                    anchors.verticalCenter: parent.verticalCenter; x: 14; spacing: 5
                    Label { text: qsTranslate("Piano",modelData); color: "#d3e6e1" }
                    Caption { text: qsTranslate("Piano","等待选择版本") }
                }
            }
        }
    }
    ColumnLayout {
        id: tracks; Layout.fillWidth: true
        visible: form.topic === "多轨编配" || form.topic === "成品版本" || form.topic === "总谱与分谱"
        Caption { text: form.topic === "总谱与分谱" ? qsTranslate("Piano","谱面预览") : qsTranslate("Piano","轨道列表") }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 54; color: "#15212a"; radius: 6
            Caption { anchors.centerIn: parent; text: form.topic === "多轨编配" ? qsTranslate("Piano","尚未载入编配轨道") : qsTranslate("Piano","尚未选择成品版本") }
        }
    }
    ColumnLayout {
        id: clip; Layout.fillWidth: true
        visible: form.topic === "高潮范围" || form.topic === "旋律保护" || form.topic === "节拍与拍号"
        Caption { text: qsTranslate("Piano","工程原录音") }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 58; radius: 6; color: "#14212a"; clip: true
            Canvas {
                id: envelope; anchors.fill: parent
                property var peaks: form.session.peaks
                onPeaksChanged: requestPaint()
                onWidthChanged: requestPaint()
                onVisibleChanged: if (visible) requestPaint()
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    ctx.strokeStyle = "#70b7a6"
                    ctx.beginPath()
                    for (var i = 0; i < peaks.length; ++i) {
                        var x = i * width / peaks.length
                        var amp = Math.max(0.5, peaks[i] * height * 0.45)
                        ctx.moveTo(x, height / 2 - amp)
                        ctx.lineTo(x, height / 2 + amp)
                    }
                    ctx.stroke()
                }
            }
            Caption { anchors.centerIn: parent; visible: !form.session.peaks.length; text: qsTranslate("Piano","尚无可显示的工程波形") }
        }
    }
}
