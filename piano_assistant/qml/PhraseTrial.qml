import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native

ColumnLayout {
    id: view
    required property var bridge
    required property var session
    property var rows: session.trials || []
    property int choice: choices.currentIndex
    property var selected: rows[choice] || {}
    property bool current: rows.length > 0 && rows[0].id === session.draftVersion && !session.dirty
    property string action: ""
    spacing: 9
    enabled: session.loaded && !session.busy
    function save(op) {
        action = op
        if (op === "midi") midi.open()
        else archive.open()
    }
    Native.FileDialog {
        id: archive; fileMode: Native.FileDialog.SaveFile
        title: qsTranslate("Piano","保存并打开新的工程副本"); defaultSuffix: "piano"
        nameFilters: ["Piano (*.piano)"]; options: Native.FileDialog.DontConfirmOverwrite
        onAccepted: view.bridge.trialFile(view.action,view.choice,selectedFile.toString())
    }
    Native.FileDialog {
        id: midi; fileMode: Native.FileDialog.SaveFile
        title: qsTranslate("Piano","导出所选版本"); defaultSuffix: "mid"; nameFilters: ["MIDI (*.mid)"]
        options: Native.FileDialog.DontConfirmOverwrite
        onAccepted: view.bridge.trialFile("midi",view.choice,selectedFile.toString())
    }
    Label { text: qsTranslate("Piano","乐句试听"); font.pixelSize: 20; color: "#edf5f5" }
    Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#b5caca"
        text: view.rows.length ? qsTranslate("Piano","离线提议 · 三拍意图 · 23 个旋律音已锁定") : qsTranslate("Piano","打开配置了本地听审方案的工程副本。") }
    Button { visible: !view.rows.length; text: qsTranslate("Piano","准备候选并另存"); onClicked: view.save("prepare") }
    ColumnLayout {
        visible: view.rows.length > 0
        Layout.fillWidth: true; spacing: 8
        Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#cbdadd"; text: view.rows.length ? view.rows[0].reason : "" }
        ComboBox { id: choices; model: view.rows; textRole: "label"; Layout.preferredWidth: 220; Accessible.name: qsTranslate("Piano","选择试听版本")
            palette.window: "#283642"; palette.text: "#eef4f4"; palette.buttonText: "#eef4f4"
            palette.button: "#293944"; palette.highlightedText: "#12342b" }
        Label { visible: view.choice>0; Layout.fillWidth: true; wrapMode: Text.Wrap; text: (view.selected.reason || "") + (view.selected.targets ? "　" + view.selected.targets : ""); color: "#c6dbda" }
        RowLayout {
            CheckBox { id: focusRange; text: qsTranslate("Piano","定位差异片段"); checked: true }
            CheckBox { id: repeat; text: qsTranslate("Piano","循环"); checked: true }
        }
        RowLayout {
            Button { text: qsTranslate("Piano","听基准"); onClicked: view.bridge.listenTrial(0,focusRange.checked,repeat.checked) }
            Button { text: qsTranslate("Piano","听所选"); onClicked: view.bridge.listenTrial(view.choice,focusRange.checked,repeat.checked) }
            Button { text: qsTranslate("Piano","原录音参考"); onClicked: view.bridge.listenTrial(-1,focusRange.checked,repeat.checked) }
            Button { text: qsTranslate("Piano","停止"); onClicked: view.bridge.stop() }
        }
        RowLayout {
            Button { text: qsTranslate("Piano","导出所选 MIDI"); onClicked: view.save("midi") }
            Button { text: qsTranslate("Piano","采用并另存"); enabled: view.current && view.choice>0; onClicked: view.save("adopt") }
            Button { text: qsTranslate("Piano","回退基准并另存"); enabled: !!view.session.adoptedTrial && !view.session.dirty; onClicked: view.save("restore") }
        }
        Button { text: qsTranslate("Piano","测试反馈 · 保留旋律，左手再疏一点"); enabled: view.current && view.choice>0 && !(view.selected.label || "").includes("测试"); onClicked: view.save("feedback") }
        Label { visible: !!view.session.adoptedTrial; color: "#78ddc0"; text: qsTranslate("Piano","当前采用 · ") + (view.rows.find(r=>r.id===view.session.adoptedTrial) || {}).label }
    }
}
