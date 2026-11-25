import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ScrollView {
    id: root
    required property var controller
    property bool busy: false
    property bool lightTheme: false
    property bool extraOptions: false
    readonly property bool compact: lightTheme && height < 560
    readonly property int pad: compact ? 12 : 18
    readonly property color ink: lightTheme ? "#1e2724" : "#edf4fa"
    readonly property color quietInk: lightTheme ? "#4f625b" : "#a7b5c5"
    readonly property color surface: lightTheme ? "#fdfaf3" : "#202b37"
    readonly property color success: lightTheme ? "#e7eee4" : "#203e38"
    property var m: controller.state
    onMChanged: {
        if (m.phase === "complete" && m.result)
            Qt.callLater(function() { root.contentItem.contentY = 0 })
    }
    signal openResult(string path)
    clip: true
    contentWidth: availableWidth
    component Copy: Text {
        color: root.quietInk; font.pixelSize: 14; wrapMode: Text.Wrap
        Layout.fillWidth: true
    }
    component Title: Copy { color: root.ink; font.pixelSize: 20; font.weight: Font.DemiBold }
    component Act: Button {
        id: button
        property bool accent: false
        implicitHeight: 40
        font.pixelSize: 14
        contentItem: Text { text: button.text; color: root.lightTheme ? (!button.enabled ? "#5b5e58" : button.accent ? "#ffffff" : "#20352f") : !button.enabled ? "#687785" : button.accent ? "#10382c" : "#edf4fa"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font: button.font }
        background: Rectangle { radius: root.lightTheme ? 4 : 7; color: root.lightTheme ? (!button.enabled ? "#ebe8df" : button.accent ? (button.hovered ? "#205e51" : "#154d43") : button.hovered ? "#e1e5dd" : "#faf7ef") : !button.enabled ? "#26313c" : button.accent ? "#78ddc0" : button.hovered ? "#384b59" : "#293945"; border.color: root.lightTheme ? (button.activeFocus ? "#226f5e" : button.accent ? "transparent" : "#c9d2c8") : button.activeFocus ? "#b9ffe8" : "#456052" }
        leftPadding: 18; rightPadding: 18
    }
    FileDialog {
        id: audioDialog; title: qsTranslate("Piano","选择本地钢琴录音")
        nameFilters: [qsTranslate("Piano","录音 (*.m4a *.mp3 *.wav)")]
        onAccepted: root.controller.selectAudio(selectedFile.toString())
    }
    FileDialog {
        id: targetDialog; title: qsTranslate("Piano","保存转录项目（使用新文件名）")
        fileMode: FileDialog.SaveFile; defaultSuffix: "piano"; nameFilters: [qsTranslate("Piano","Piano 项目 (*.piano)")]
        onAccepted: root.controller.setTarget(selectedFile.toString())
    }
    ColumnLayout {
        width: root.availableWidth; spacing: root.compact ? 8 : 14
        Title { text: qsTranslate("Piano","项目素材与转录"); font.pixelSize: root.compact ? 23 : 26; Layout.topMargin: root.compact ? 0 : 8 }
        Rectangle {
            visible: !!root.m.result; Layout.fillWidth: true; implicitHeight: resultColumn.implicitHeight+2*root.pad; color: root.success; radius: root.lightTheme ? 5 : 12
            ColumnLayout {
                id: resultColumn; anchors.fill: parent; anchors.margins: root.pad; spacing: 10
                Title { text: qsTranslate("Piano","转录结果已保存") }
                Copy { text: root.lightTheme ? root.m.result.split(/[/\\]/).pop() : root.m.result; color: root.lightTheme ? "#2e6152" : "#bcebdc" }
                RowLayout {
                    Copy { visible: !root.lightTheme; text: qsTranslate("Piano","原录音与初始 MIDI 已保留；后续修改另存。") }
                    Act { objectName: "openTranscription"; text: qsTranslate("Piano","进入编辑与核对 →"); accent: true; enabled: !root.busy; onClicked: root.openResult(root.m.result) }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: audioColumn.implicitHeight+2*root.pad; radius: root.lightTheme ? 5 : 12; color: root.surface; border.color: root.lightTheme ? "#d8d9cf" : "transparent"
            ColumnLayout {
                id: audioColumn; anchors.fill: parent; anchors.margins: root.pad; spacing: root.compact ? 8 : 12
                RowLayout {
                    Title { text: qsTranslate("Piano","01  原录音") }
                    Act { objectName: "chooseAudio"; text: root.m.ready ? qsTranslate("Piano","更换录音…") : qsTranslate("Piano","选择录音…"); accent: !root.m.ready; enabled: !root.busy; onClicked: audioDialog.open() }
                }
                Copy { text: root.m.sample.source_name || "M4A / MP3 / WAV"; color: root.ink; font.pixelSize: 17 }
                Canvas {
                    id: wave; Layout.fillWidth: true; implicitHeight: root.compact ? 44 : 76
                    Connections { target: root.controller; function onChanged() { wave.requestPaint() } }
                    onWidthChanged: requestPaint()
                    onPaint: {
                        var c=getContext("2d"); c.reset(); c.fillStyle=root.lightTheme ? "#e9eee7" : "#151e28"; c.fillRect(0,0,width,height)
                        c.strokeStyle=root.lightTheme ? "#397969" : "#78ddc0"
                        for(var i=0;i<root.m.peaks.length;i++) {
                            var x=i*width/root.m.peaks.length,h=Math.max(1,root.m.peaks[i]*(height-10)/2)
                            c.beginPath(); c.moveTo(x,height/2-h); c.lineTo(x,height/2+h); c.stroke()
                        }
                    }
                    Rectangle { visible: root.m.playing; width: 2; height: parent.height; color: root.lightTheme ? "#185a4f" : "#fff0be"; x: root.m.position/Math.max(.1,root.m.duration)*parent.width }
                }
                RowLayout {
                    Act { objectName: "audioPlay"; text: (root.m.playing ? qsTranslate("Piano","■ 停止试听") : qsTranslate("Piano","▶ 试听录音")).replace(/^[■▶]\s*/, ""); enabled: root.m.ready && !root.busy; onClicked: root.controller.play() }
                    Copy { text: root.m.ready ? root.m.position.toFixed(1)+" / "+root.m.duration.toFixed(1)+qsTranslate("Piano"," 秒") : qsTranslate("Piano","选择录音后可试听") }
                    Copy { visible: !root.lightTheme; text: root.m.ready ? qsTranslate("Piano","✓ 本地副本已保留") : ""; horizontalAlignment: Text.AlignRight }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: jobColumn.implicitHeight+2*root.pad; radius: root.lightTheme ? 5 : 12; color: root.surface; border.color: root.lightTheme ? "#d8d9cf" : "transparent"
            ColumnLayout {
                id: jobColumn; anchors.fill: parent; anchors.margins: root.pad; spacing: root.compact ? 8 : 12
                Title { text: qsTranslate("Piano","02  钢琴转 MIDI") }
                Act {
                    visible: root.lightTheme
                    objectName: "transcriptionOptions"
                    text: qsTranslate("Piano","高级选项") + (root.extraOptions ? "  −" : "  +")
                    onClicked: root.extraOptions = !root.extraOptions
                }
                RowLayout {
                    visible: !root.lightTheme || root.extraOptions
                    Repeater {
                        model: root.m.backends
                        delegate: Act {
                            required property var modelData
                            text: (root.m.backend === modelData.name ? "✓  " : "")+modelData.label+(modelData.available ? "" : qsTranslate("Piano"," · 不可用"))
                            accent: root.m.backend === modelData.name
                            enabled: modelData.available && !root.busy
                            onClicked: root.controller.setBackend(modelData.name)
                            ToolTip.visible: hovered; ToolTip.text: modelData.detail
                        }
                    }
                }
                Copy { visible: !root.lightTheme || root.extraOptions || !root.m.backend; text: root.m.backend === "transkun" ? qsTranslate("Piano","估计钢琴音符、力度与踏板；转录后需核对。") : root.m.backend === "basic-pitch" ? qsTranslate("Piano","通用音高转录；力度为模型代理值，不估计踏板。") : qsTranslate("Piano","未找到可用的本地转录组件与权重。") }
                RowLayout {
                    visible: !root.lightTheme || root.extraOptions
                    Copy { text: root.m.target || qsTranslate("Piano","选择录音后生成新项目路径"); elide: Text.ElideMiddle; wrapMode: Text.NoWrap; ToolTip.visible: pathMouse.containsMouse; ToolTip.text: root.m.target; MouseArea { id: pathMouse; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton } }
                    Act { objectName: "chooseTarget"; text: qsTranslate("Piano","保存位置…"); enabled: root.m.ready && !root.busy; onClicked: targetDialog.open() }
                }
                RowLayout {
                    Act { objectName: "startTranscription"; text: root.m.running ? qsTranslate("Piano","转录中…") : root.m.phase === "failed" || root.m.phase === "cancelled" ? qsTranslate("Piano","重新转录") : qsTranslate("Piano","开始转录"); accent: !root.lightTheme || !root.m.result; enabled: root.m.ready && !!root.m.backend && !root.busy; onClicked: root.controller.start() }
                    BusyIndicator { running: root.m.running || root.m.phase === "preparing"; visible: running; implicitWidth: 32; implicitHeight: 32 }
                    Copy { text: root.m.status+(root.m.running ? " · "+root.m.elapsed+qsTranslate("Piano"," 秒") : ""); color: root.lightTheme ? "#2e6152" : "#bcebdc" }
                    Act { objectName: "cancelTranscription"; visible: root.m.running; text: root.m.cancelPending ? qsTranslate("Piano","正在取消…") : qsTranslate("Piano","取消转录"); enabled: !root.m.cancelPending; onClicked: root.controller.cancel() }
                }
                Copy { visible: !!root.m.error; text: root.m.error; color: root.lightTheme ? "#8d3529" : "#ffb4a6"; maximumLineCount: 5; elide: Text.ElideRight }
                Copy { visible: !!root.m.evidence && (!root.lightTheme || root.extraOptions); text: qsTranslate("Piano","任务记录：")+root.m.evidence; font.pixelSize: 12; elide: Text.ElideMiddle; wrapMode: Text.NoWrap }
            }
        }
        Item { implicitHeight: 10 }
    }
}
