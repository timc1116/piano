import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native

ColumnLayout {
    id: panel
    required property var session
    required property var bridge
    property alias advancedOpen: panel.details
    signal scoreRequested(string candidateId)
    readonly property bool bound: !!chosen && session.duet?.candidate === chosen
    readonly property bool canSave: session.loaded && !session.dirty && !session.busy
    readonly property string audible: session.trackPlaying || ""
    readonly property bool comparisonOn: audible === "original" || (!!chosen && audible === chosen)
    property string side: "original"
    property real cursor: 0
    property real rangeEnd: -1
    property real rangeStart: 0
    function resetCursor(){cursor=0; rangeStart=0; rangeEnd=-1}
    function precise(which,start,end){
        side=which; rangeStart=start; rangeEnd=end; cursor=start
        bridge.listenMix(chosen,which,start,end)
    }
    property int projectEpoch: 0
    property bool details: false
    property string pendingCandidate: ""
    property int pendingEpoch: -1
    property var pendingEnds: []
    function choose(id) {
        if (!mixes.some(row=>row.id===id)) return
        if (chosen === id) return
        if (audible) bridge.stop()
        chosen=id; side="mix"; resetCursor(); resetFields()
    }
    function changeSide(value) {
        if (side === value) return
        if (audible) bridge.stop()
        side=value; resetCursor()
    }
    function toggle() {
        if (comparisonOn) { cursor=bridge.position; bridge.stop(); return }
        const total = rangeEnd>0 ? rangeEnd : side === "original" ? session.duration : mix.duration
        if (!(total > 0)) return
        bridge.listenMix(side === "original" ? "" : chosen,side,cursor>=rangeStart && cursor<total-0.03 ? cursor : rangeStart,total)
    }
    function stamp(seconds) {
        const t=Math.max(0,Math.round(seconds || 0))
        return Math.floor(t/60)+":"+String(t%60).padStart(2,"0")
    }
    spacing: 14
    palette: WorkspacePalette { lightTheme: true }
    StemEditor { id: stemGuide; onAdvanced: profile.open() }
    Native.FileDialog {
        id: profile; nameFilters: ["JSON (*.json)"]
        title: qsTranslate("Piano","关联分轨校对资料")
        onAccepted: if (stemGuide.activeCandidate && panel.chosen === stemGuide.candidateId)
            panel.bridge.bindDuet(stemGuide.candidateId,selectedFile.toString())
    }
    component Copy: Label {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        color: "#475d53"; font.pixelSize: 14
    }
    component Section: Rectangle {
        Layout.fillWidth: true; color: "#fdfaf3"; radius: 5; border.color: "#d8d9cf"
    }
    property var mixes: session.mixes || []
    property string chosen: ""
    property var mix: mixes.find(row => row.id === chosen) || {}
    property string operation: ""
    property string audioUrl: ""
    property string keyboardAudio: ""
    property string keyboardMidi: ""
    onChosenChanged: { keyboardAudio = ""; keyboardMidi = "" }
    function save(action) {
        if (!canSave) return
        operation = action
        pendingCandidate=action==="restore" ? (mixes.find(r=>r.adopted)?.id || "") : chosen
        pendingEpoch=projectEpoch
        pendingEnds=action==="adopt" ? [mix.originalStart,mix.originalEnd,mix.mixStart,mix.mixEnd]
            : [seconds(a),seconds(b),seconds(c),seconds(d)]
        archive.open()
    }
    function seconds(field) {
        return field.text.trim() === "" ? NaN : Number(field.text)
    }
    function resetFields() {
        function display(value) { return value === undefined ? "" : String(value) }
        a.text = display(mix.originalStart)
        b.text = display(mix.originalEnd)
        c.text = display(mix.mixStart)
        d.text = display(mix.mixEnd)
    }
    Connections {
        target: panel.bridge
        function onProjectOpened() {
            panel.projectEpoch++
            panel.details=false; panel.side="original"; panel.resetCursor()
            audio.close(); archive.close(); excerpt.close(); stemDialog.close(); midiDialog.close(); profile.close()
            panel.keyboardAudio = ""
            panel.keyboardMidi = ""
            Qt.callLater(function() {
                const active = panel.mixes.filter(row => row.adopted)
                panel.chosen = panel.session.duet.candidate || (active.length === 1 ? active[0].id : panel.mixes[0]?.id || "")
                panel.resetFields()
            })
        }
    }
    Component.onCompleted: { chosen=mixes[0]?.id || ""; resetFields() }
    onVisibleChanged: {
        if (!visible) { details=false; return }
        if (!mixes.some(row=>row.id===chosen)) choose(mixes[0]?.id || "")
    }
    Native.FileDialog {
        id: audio
        title: qsTranslate("Piano","选择已下载的编配音频")
        nameFilters: [qsTranslate("Piano","音频 (*.wav *.mp3 *.m4a *.flac)")]
        onAccepted: { panel.audioUrl = selectedFile.toString(); panel.save("import") }
    }
    Native.FileDialog {
        id: excerpt
        property string boundCandidate: ""
        property int boundEpoch: -1
        property string boundAudio: ""
        property string boundMidi: ""
        function prepare() { boundCandidate=panel.chosen; boundEpoch=panel.projectEpoch; boundAudio=panel.keyboardAudio; boundMidi=panel.keyboardMidi; open() }
        fileMode: Native.FileDialog.SaveFile
        title: qsTranslate("Piano","另存独立钢琴谱草稿")
        defaultSuffix: "piano"
        options: Native.FileDialog.DontConfirmOverwrite
        nameFilters: ["Piano (*.piano)"]
        onAccepted: if (panel.canSave && boundEpoch===panel.projectEpoch && boundCandidate===panel.chosen) panel.bridge.generateKeyboardDraft(boundCandidate,boundAudio,boundMidi,selectedFile.toString())
    }
    Native.FileDialog {
        id: stemDialog
        title: qsTranslate("Piano","选择此候选对应的独立全长键盘分轨")
        nameFilters: [qsTranslate("Piano","键盘音频 (*.wav *.flac *.mp3 *.m4a)")]
        onAccepted: { panel.keyboardAudio = selectedFile.toString(); panel.keyboardMidi = "" }
    }
    Native.FileDialog {
        id: midiDialog
        title: qsTranslate("Piano","选择此键盘分轨对应的 MIDI")
        nameFilters: [qsTranslate("Piano","键盘 MIDI (*.mid *.midi)")]
        onAccepted: panel.keyboardMidi = selectedFile.toString()
    }
    Native.FileDialog {
        id: archive
        objectName: "compareArchive"
        fileMode: Native.FileDialog.SaveFile
        title: qsTranslate("Piano","保存并打开新的工程副本")
        defaultSuffix: "piano"
        nameFilters: ["Piano (*.piano)"]
        options: Native.FileDialog.DontConfirmOverwrite
        onAccepted: if (panel.canSave && panel.pendingEpoch === panel.projectEpoch &&
            (panel.operation === "import" || panel.mixes.some(row=>row.id===panel.pendingCandidate)))
            panel.bridge.mixFile(panel.operation, panel.pendingCandidate, panel.audioUrl, selectedFile.toString(),
                panel.pendingEnds[0],panel.pendingEnds[1],panel.pendingEnds[2],panel.pendingEnds[3])
    }

    Section {
        implicitHeight: hero.implicitHeight+28
        ColumnLayout {
            id: hero; anchors.fill: parent; anchors.margins: 14; spacing: 8
            Copy { text: qsTranslate("Piano","先试听，再决定要不要采用。选中候选不会改动原录音。") }
            RowLayout {
                Layout.fillWidth: true
                StudioButton {
                    objectName: "compareOriginal"
                    text: qsTranslate("Piano","原录音")
                    marked: panel.side === "original"
                    enabled: !!panel.session.audioReady
                    onClicked: panel.changeSide("original")
                }
                StudioButton {
                    objectName: "compareCandidate"
                    text: qsTranslate("Piano","所选候选")
                    marked: panel.side === "mix"
                    enabled: !!panel.chosen
                    onClicked: panel.changeSide("mix")
                }
                StudioButton {
                    objectName: "comparePlayback"
                    outline: true
                    text: panel.comparisonOn ? qsTranslate("Piano","暂停") : qsTranslate("Piano","试听")
                    enabled: panel.side === "mix" ? !!panel.chosen : !!panel.session.audioReady
                    onClicked: panel.toggle()
                }
                Item { Layout.fillWidth: true }
            }
            Copy {
                text: panel.comparisonOn
                    ? qsTranslate("Piano","正在试听：%1 · %2").arg(panel.audible==="original" ? qsTranslate("Piano","原录音") : panel.mix.label || "").arg(panel.stamp(panel.bridge.position))
                    : panel.side==="original" ? qsTranslate("Piano","原录音") : panel.mix.label || ""
            }
        }
    }
    Section {
        implicitHeight: versions.implicitHeight+28
        ColumnLayout {
            id: versions; anchors.fill: parent; anchors.margins: 14; spacing: 4
            Copy { text: qsTranslate("Piano","候选版本"); font.weight: Font.DemiBold }
            Copy { visible: !panel.mixes.length; text: qsTranslate("Piano","这个项目还没有候选。可以回编配台扩写，或在高级操作导入已有候选。") }
            Repeater {
                model: panel.mixes
                RowLayout {
                    Layout.fillWidth: true
                    required property var modelData
                    RadioButton {
                        autoExclusive: false
                        objectName: "selectCover-" + modelData.id
                        Layout.fillWidth: true
                        text: modelData.label
                        checked: modelData.id === panel.chosen
                        onClicked: { panel.choose(modelData.id); checked = Qt.binding(()=>modelData.id===panel.chosen) }
                    }
                    Label { text: modelData.adopted ? qsTranslate("Piano","已采用") : ""; color: "#226757" }
                    Label { text: panel.stamp(modelData.duration); color: "#475d53" }
                }
            }
        }
    }
    Section {
        visible: !!panel.chosen
        implicitHeight: next.implicitHeight+28
        ColumnLayout {
            id: next; anchors.fill: parent; anchors.margins: 14; spacing: 8
            Copy {
                text: panel.session.dirty ? qsTranslate("Piano","有未保存的修改。请先另存并重开副本。")
                    : panel.mix.adopted ? qsTranslate("Piano","这版已采用。可另存回到原录音，原项目不会被覆盖。")
                    : qsTranslate("Piano","喜欢这版，可以采用并另存。原项目不会被覆盖。")
            }
            RowLayout {
                Layout.fillWidth: true
                StudioButton {
                    objectName: "compareNext"; marked: true
                    enabled: panel.canSave
                    text: panel.mix.adopted ? qsTranslate("Piano","恢复原琴并另存") : qsTranslate("Piano","采用编配并另存")
                    onClicked: panel.save(panel.mix.adopted ? "restore" : "adopt")
                }
                StudioButton {
                    objectName: "compareAdvanced"; outline: true
                    text: panel.details ? qsTranslate("Piano","收起高级操作") : qsTranslate("Piano","高级操作")
                    onClicked: panel.details=!panel.details
                }
                Item { Layout.fillWidth: true }
            }
        }
    }
    StudioButton {
        objectName: "compareAdvancedEmpty"; visible: !panel.chosen && panel.session.loaded; outline: true
        text: panel.details ? qsTranslate("Piano","收起高级操作") : qsTranslate("Piano","高级操作")
        onClicked: panel.details=!panel.details
    }
    Section {
        visible: panel.details
        implicitHeight: advanced.implicitHeight+28
        ColumnLayout {
            id: advanced; anchors.fill: parent; anchors.margins: 14; spacing: 8
            StudioButton { text: qsTranslate("Piano","导入编配音频并另存"); enabled: panel.canSave; onClicked: audio.open() }
            StudioButton { objectName: "compareStemGuide"; visible: !!panel.chosen; enabled: panel.canSave; text: qsTranslate("Piano","关联分轨"); onClicked: stemGuide.start(panel.chosen) }
            StudioButton { visible: panel.bound; text: qsTranslate("Piano","打开乐谱台"); onClicked: panel.scoreRequested(panel.chosen) }
            Copy { visible: !!panel.chosen; text: qsTranslate("Piano","精确试听范围（秒）") }
            GridLayout {
                visible: !!panel.chosen
                columns: 4
                Label { text: qsTranslate("Piano","原琴") }
                TextField { id: a; Accessible.name: qsTranslate("Piano","原琴起点"); Layout.preferredWidth: 74 }
                TextField { id: b; Accessible.name: qsTranslate("Piano","原琴终点"); Layout.preferredWidth: 74 }
                StudioButton { text: qsTranslate("Piano","听原琴"); onClicked: { panel.precise("original",panel.seconds(a),panel.seconds(b)) } }
                Label { text: qsTranslate("Piano","编配") }
                TextField { id: c; Accessible.name: qsTranslate("Piano","编配起点"); Layout.preferredWidth: 74 }
                TextField { id: d; Accessible.name: qsTranslate("Piano","编配终点"); Layout.preferredWidth: 74 }
                StudioButton { text: qsTranslate("Piano","听编配"); onClicked: { panel.precise("mix",panel.seconds(c),panel.seconds(d)) } }
            }
            StudioButton { visible: !!panel.chosen; enabled: panel.canSave; text: qsTranslate("Piano","保存标记并另存"); onClicked: panel.save("marks") }
            StudioButton { visible: !!panel.chosen && !panel.mix.adopted && panel.mixes.some(r=>r.adopted); enabled: panel.canSave; text: qsTranslate("Piano","恢复原琴并另存"); onClicked: panel.save("restore") }
            Copy { visible: !!panel.chosen; text: qsTranslate("Piano","仅生成钢琴谱时，可选用独立键盘分轨。") }
            Copy { visible: !!panel.keyboardAudio; text: decodeURIComponent(panel.keyboardAudio.split("/").pop()) + (panel.keyboardMidi ? "  /  "+decodeURIComponent(panel.keyboardMidi.split("/").pop()) : "") }
            GridLayout {
                visible: !!panel.chosen; columns: panel.width < 700 ? 2 : 3
                StudioButton { text: qsTranslate("Piano","选择键盘分轨"); enabled: panel.canSave; onClicked: stemDialog.open() }
                StudioButton { text: qsTranslate("Piano","配对键盘 MIDI"); enabled: panel.canSave && !!panel.keyboardAudio; onClicked: midiDialog.open() }
                StudioButton {
                    objectName: "generateKeyboardDraft"; text: qsTranslate("Piano","生成钢琴谱草稿")
                    enabled: panel.canSave && (!!panel.keyboardAudio || !!panel.mix.keyboard)
                    onClicked: excerpt.prepare()
                }
            }
            DuetReview {
                Layout.fillWidth: true
                visible: panel.bound && panel.session.duet?.schema !== "candidate-stems-v1"
                lightTheme: true; bridge: panel.bridge; session: panel.session; chosen: panel.chosen
            }
        }
    }
}
