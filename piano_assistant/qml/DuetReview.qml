import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native

ColumnLayout {
    id: root
    required property var bridge
    required property var session
    required property string chosen
    readonly property var doc: session.duet || ({})
    readonly property bool bound: !!chosen && doc.candidate === chosen
    readonly property var beats: bound ? doc.beats : []
    property bool lightTheme: false
    property string part: "Ensemble"
    readonly property var pages: (session.duetPages || ({}))[part] || []
    property real segmentStart: beats.length ? beats[0] : 0
    onSegmentStartChanged: start.text = segmentStart.toFixed(3)
    Native.FileDialog {
        id: file; title: qsTranslate("Piano","选择双轨局部校对资料"); nameFilters: [qsTranslate("Piano","校对资料 (*.json)")]
        onAccepted: root.bridge.bindDuet(root.chosen,selectedFile.toString())
    }
    RowLayout {
        visible: !root.bound
        Button { text: qsTranslate("Piano","关联本地双轨并另存"); onClicked: root.bridge.bindDuet(root.chosen,"") }
        Button { text: qsTranslate("Piano","选择双轨校对资料…"); onClicked: file.open() }
    }
    ColumnLayout {
        visible: root.bound
        Label { text: root.bound ? root.doc.title+qsTranslate("Piano","  ·  双轨局部校对") : ""; font.pixelSize: 20; color: root.lightTheme ? "#226757" : "#8fe2ca" }
        Label { text: root.bound ? qsTranslate("Piano","钢琴  ")+root.doc.piano+qsTranslate("Piano","    小提琴  ")+root.doc.violin : "" }
        Label { text: root.beats.length ? root.beats[0].toFixed(3)+"–"+root.beats[root.beats.length-1].toFixed(3)+qsTranslate("Piano"," 秒    ")+(root.beats.length-1)/root.doc.meter+qsTranslate("Piano"," 小节   ·   ")+root.doc.meter+"/4" : "" }
        GridLayout {
            columns: root.width < 760 ? 3 : 7
            Label { text: qsTranslate("Piano","共用起点（秒）") }
            TextField { id: start; Layout.preferredWidth: 82; Accessible.name: qsTranslate("Piano","双轨试听起点") }
            Repeater {
                model: ["Piano","Violin","Ensemble"]
                Button {
                    required property int index
                    required property string modelData
                    text: [qsTranslate("Piano","听钢琴"),qsTranslate("Piano","听小提琴"),qsTranslate("Piano","听合奏")][index]
                    onClicked: root.bridge.reviewDuet(root.chosen,modelData,Number(start.text))
                }
            }
            Button { text: qsTranslate("Piano","停止双轨"); onClicked: root.bridge.stop() }
        }
        Label { visible: root.session.trialPlaying; text: qsTranslate("Piano","播放位置  ")+root.bridge.position.toFixed(3)+qsTranslate("Piano"," 秒") }
        GridLayout {
            columns: root.width < 760 ? 3 : 7
            Button { text: qsTranslate("Piano","生成局部三份谱面"); onClicked: root.bridge.reviewDuet(root.chosen,"generate",0) }
            Button { text: qsTranslate("Piano","生成全曲三份谱面"); onClicked: root.bridge.reviewDuet(root.chosen,"generateFull",0) }
            Button { enabled: root.pages.length>0; text: qsTranslate("Piano","导出 MusicXML 与 MIDI"); onClicked: root.bridge.reviewDuet(root.chosen,"export",0) }
        }
        GridLayout {
            columns: root.width < 760 ? 3 : 7
            visible: root.pages.length > 0
            Repeater {
                model: ["Piano","Violin","Ensemble"]
                Button {
                    required property string modelData
                    required property int index
                    text: [qsTranslate("Piano","钢琴双谱表"),qsTranslate("Piano","小提琴分谱"),qsTranslate("Piano","合奏总谱")][index]
                    highlighted: root.part === modelData
                    onClicked: root.part = modelData
                }
            }
        }
        Repeater {
            model: root.pages
            Image {
                required property string modelData
                Layout.fillWidth: true
                Layout.preferredHeight: width * (sourceSize.height / Math.max(1,sourceSize.width))
                source: modelData; fillMode: Image.PreserveAspectFit
                Rectangle { anchors.fill: parent; z: -1; color: "white" }
            }
        }
    }
}
