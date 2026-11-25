import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var session
    required property var bridge
    property bool guided: false
    property string inlineError: ""
    property string errorArea: ""
    signal locate(Item control)
    signal previewRequested()
    readonly property var missing: session.phraseRequirements || ({})
    readonly property string step: ["source","targets","range","voices","first","bars"].find(k => !!missing[k]) || "confirm"
    function locateStep() {
        if (!guided || !visible) return
        if (step === "targets") targetsOnly = false
        const target = step === "voices" && adopt.visible ? adopt :
                       step === "targets" || step === "voices" ? roll :
                       step === "source" ? summary : chart
        locate(target)
        if (step === "confirm") confirmButton.forceActiveFocus()
    }
    onGuidedChanged: {
        inlineError = ""
        if (guided) Qt.callLater(locateStep)
    }
    onStepChanged: {
        inlineError = ""
        if (guided) Qt.callLater(locateStep)
    }
    property var doc: session.phrase
    property var beats: doc.beats || []
    property int chosen: -1
    property var picked: []
    property bool targetsOnly: true
    readonly property var limits: session.phraseBounds
    readonly property real leftTime: beats.length ? Math.min(beats[0],limits[0]) : 0
    readonly property real span: beats.length ? Math.max(.025, Math.max(beats[beats.length-1],limits[1])-leftTime) : 1
    readonly property var shown: (session.phraseNotes || []).filter(n => !targetsOnly || doc.targets.indexOf(n.id) >= 0)
    readonly property var pitches: shown.map(n => n.pitch)
    readonly property int low: pitches.length ? Math.min(...pitches)-1 : 48
    readonly property int high: pitches.length ? Math.max(...pitches)+1 : 72
    spacing: 8
    enabled: session.loaded && !session.busy
    function change(action, value) {
        if (guided) {
            errorArea = action === "adopt_v3" || action === "voice" ? "voices" : "beats"
            inlineError = bridge.editPhraseInline(action, JSON.stringify(value))
        }
        else bridge.editPhrase(action, JSON.stringify(value))
    }
    function choose(i) { chosen=i; if (i >= 0 && i < beats.length) seconds.text=beats[i].toFixed(6) }
    function xAt(t) { return 10+(t-leftTime)/span*(chart.width-20) }
    function yAt(p) { return 5+(high-p)/(high-low)*(roll.height-12) }
    function assign(role) { change("voice",[picked,role]); picked=[] }
    onVisibleChanged: if (!visible && session.gestureKind==="beat") bridge.cancelGesture()
    readonly property real chosenTime: chosen>=0 && chosen<beats.length ? beats[chosen] : -1
    onChosenTimeChanged: if (chosenTime>=0) seconds.text=chosenTime.toFixed(6)
    Connections { target: root.bridge; function onProjectOpened() { root.chosen=-1; root.picked=[]; root.targetsOnly=true } }
    property bool lightTheme: false
    component LabelText: Text { color: root.lightTheme ? "#435d53" : "#bac9d6"; font.pixelSize: 14; wrapMode: Text.Wrap; Layout.fillWidth: true }
    component Tool: Button {
        id: button; implicitHeight: 30; leftPadding: 10; rightPadding: 10
        contentItem: Text { text: button.text; color: button.enabled ? "#e1ede9" : "#89979d"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { color: button.down ? "#346052" : "#233540"; border.color: button.activeFocus ? "#80dcbe" : "#435661"; radius: 5 }
    }
    Tool { visible: !root.guided; text: session.localMode ? qsTranslate("Piano","切换至全曲谱") : qsTranslate("Piano","开始局部记谱"); onClicked: bridge.usePhrase(!session.localMode) }
    ColumnLayout {
        visible: root.session.localMode; Layout.fillWidth: true; spacing: 8
        LabelText { id: summary; text: root.limits.length===2 ? (root.doc.accepted===root.session.draftVersion ? qsTranslate("Piano","已确认范围　") : qsTranslate("Piano","待核乐句范围　")) + root.limits[0].toFixed(3) + " – " + root.limits[1].toFixed(3) + qsTranslate("Piano"," 秒　·　单谱表") + (root.doc.example ? qsTranslate("Piano","　·　操作示例") : "") : ""; color: root.lightTheme ? "#226757" : "#88e0c7"; font.pixelSize: 18 }
        LabelText { visible: root.guided && root.step === "source"; text: root.missing.source || "" }
        RowLayout {
            Tool { text: qsTranslate("Piano","试听原 B"); objectName: "playOriginalBeats"; enabled: !!root.doc.original_beats && root.session.audioReady; onClicked: root.bridge.auditionPhrase(true) }
            Tool { text: qsTranslate("Piano","试听当前拍点"); enabled: root.session.audioReady; onClicked: root.bridge.auditionPhrase(false) }
            Tool { text: qsTranslate("Piano","停止"); onClicked: root.bridge.stop() }
            LabelText { text: qsTranslate("Piano","左右拖动拍线，松开提交。Esc 取消，Ctrl+Z 撤销。") }
        }
        LabelText {
            readonly property bool beatStep: ["first","bars","range"].includes(root.step)
            readonly property string problem: root.errorArea === "beats" ? root.inlineError : ""
            visible: root.guided && (beatStep || problem.length > 0)
            text: problem + (beatStep ? " " + root.missing[root.step] : ""); color: root.lightTheme ? "#805426" : "#f0cc92"
        }
        Rectangle {
            id: chart; objectName: "phraseBeats"; Layout.fillWidth: true; implicitHeight: 70; clip: true; color: "#121c25"
            Rectangle { visible: root.beats.length>0; x: root.xAt(root.limits[0] || 0); width: Math.max(0,root.xAt(root.limits[1] || 0)-x); height: parent.height; color: "#203934" }
            Repeater {
                model: root.beats
                delegate: Rectangle {
                    required property real modelData; required property int index
                    readonly property bool bar: root.doc.bars.indexOf(index)>=0
                    readonly property bool moving: pointer.dragging && index===pointer.grabbed
                    readonly property bool hot: pointer.dragging ? moving : pointer.hoveredBeat===index
                    x: root.xAt(moving ? pointer.previewTime : modelData)
                    width: hot || index===root.chosen ? 3 : bar ? 2 : 1
                    height: bar ? 47 : 34; y: parent.height-height
                    color: hot ? "#acffe4" : index===root.chosen ? "white" : bar ? "#f1bd77" : "#80b7a8"
                    Text { x: parent.index===root.beats.length-1 ? -implicitWidth-3 : 3; y: 2; text: parent.index+1; color: "#cbdbd7"; font.pixelSize: 10 }
                }
            }
            Rectangle { visible: root.session.phrasePlaying; x: root.xAt(root.bridge.position); width: 2; height: parent.height; color: "#f39285" }
            MouseArea {
                id: pointer; objectName: "beatDragArea"; anchors.fill: parent
                hoverEnabled: true; preventStealing: true
                property int grabbed: -1
                property real originX
                property real previewTime: 0
                readonly property bool dragging: grabbed>=0 && root.session.gestureKind==="beat"
                readonly property int hoveredBeat: containsMouse ? hit(mouseX) : -1
                cursorShape: dragging || hoveredBeat>=0 ? Qt.SizeHorCursor : Qt.ArrowCursor
                function hit(px) {
                    let found=-1, distance=9
                    for (let i=0;i<root.beats.length;i++) {
                        const d=Math.abs(root.xAt(root.beats[i])-px)
                        if (d<distance) { found=i; distance=d }
                    }
                    return found
                }
                function at(px) {
                    const i=grabbed
                    const lo=i===0 ? 0 : root.beats[i-1]+.025
                    const hi=i+1===root.beats.length ? root.session.duration : root.beats[i+1]-.025
                    return Math.max(lo,Math.min(hi,root.beats[i]+(px-originX)*root.span/(width-20)))
                }
                onPressed: function(e) {
                    forceActiveFocus(); originX=e.x; grabbed=hit(e.x)
                    if (grabbed>=0) {
                        root.choose(grabbed); previewTime=root.beats[grabbed]
                        root.bridge.beginBeatDrag(grabbed)
                    }
                }
                onPositionChanged: function(e) { if (dragging) previewTime=at(e.x) }
                onReleased: function(e) {
                    if (dragging) root.bridge.finishBeatDrag(at(e.x))
                    else if (grabbed<0 && Math.abs(e.x-originX)>3)
                        root.picked=root.shown.filter(n=>root.xAt(n.start)<=Math.max(e.x,originX) && root.xAt(n.end)>=Math.min(e.x,originX)).map(n=>n.id)
                    grabbed=-1
                }
                onCanceled: { if (dragging) root.bridge.cancelGesture(); grabbed=-1 }
            }
            Rectangle {
                visible: pointer.pressed && pointer.grabbed<0
                x: Math.min(pointer.originX,pointer.mouseX); width: Math.abs(pointer.mouseX-pointer.originX)
                height: parent.height; color: "#3375d9c1"; border.color: "#c2eee1"
            }
            Rectangle {
                objectName: "beatDragTime"; visible: pointer.dragging
                x: Math.max(2,Math.min(parent.width-width-2,root.xAt(pointer.previewTime)+6))
                y: 2; width: stamp.implicitWidth+14; height: 23; radius: 4; color: "#a4f2d8"
                Text { id: stamp; anchors.centerIn: parent; text: qsTranslate("Piano","第 ")+(pointer.grabbed+1)+qsTranslate("Piano"," 拍　")+pointer.previewTime.toFixed(3)+qsTranslate("Piano"," 秒"); color: "#10241f"; font.pixelSize: 13 }
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 5
            Tool { text: qsTranslate("Piano","设为段首"); enabled: root.chosen>=0; onClicked: { root.change("start",root.chosen); root.picked=[] } }
            Tool { text: qsTranslate("Piano","设为段末"); enabled: root.chosen>=0; onClicked: { root.change("end",root.chosen); root.picked=[] } }
            ComboBox { id: meter; implicitHeight: 30; implicitWidth: 85; model: [qsTranslate("Piano","2 拍"),qsTranslate("Piano","3 拍"),qsTranslate("Piano","4 拍"),qsTranslate("Piano","6 拍")]; currentIndex: [2,3,4,6].indexOf(root.doc.meter); onActivated: root.change("meter",[2,3,4,6][currentIndex]) }
            ComboBox { implicitHeight: 30; implicitWidth: 115; model: [qsTranslate("Piano","四分音符"),qsTranslate("Piano","八分音符")]; currentIndex: root.doc.unit===8 ? 1 : 0; onActivated: root.change("unit",currentIndex===1 ? 8 : 4) }
            Tool { text: qsTranslate("Piano","设为第一拍并拟排小节线"); objectName: "phraseFirst"; enabled: root.chosen>=0; onClicked: root.change("first",root.chosen) }
            Tool { text: qsTranslate("Piano","切换此处小节线"); enabled: root.chosen>=0; onClicked: root.change("bar",root.chosen) }
        }
        LabelText {
            visible: !root.guided || root.step === "confirm"
            text: root.step === "confirm" && root.limits.length === 2 ?
                qsTranslate("Piano","核对本段 ") + root.limits[0].toFixed(3) + " – " + root.limits[1].toFixed(3) + qsTranslate("Piano"," 秒、") +
                root.doc.meter + "/" + root.doc.unit + qsTranslate("Piano"," 拍、声部、拍点及拟排的小节线后，点「确认并看谱」。") : root.session.scoreIssue
            color: root.lightTheme ? "#765123" : "#e7c18a"
        }
        Tool {
            id: confirmButton; text: qsTranslate("Piano","确认并看谱"); objectName: "phraseConfirm"
            visible: !root.guided || root.step === "confirm"
            enabled: root.step === "confirm" && !root.session.interacting
            onClicked: {
                root.change("confirm",null)
                if (!root.session.scoreIssue) root.previewRequested()
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 5
            TextField { id: seconds; objectName: "phraseSeconds"; implicitWidth: 105; implicitHeight: 30; placeholderText: qsTranslate("Piano","拍点秒数"); Accessible.name: qsTranslate("Piano","拍点秒数"); validator: DoubleValidator { bottom: 0; notation: DoubleValidator.StandardNotation } }
            Tool { text: qsTranslate("Piano","移动所选拍"); objectName: "phraseMove"; enabled: root.chosen>=0 && root.chosen<root.beats.length && seconds.acceptableInput && seconds.text.length>0 && seconds.text!==root.beats[root.chosen].toFixed(6); onClicked: root.change("move",[root.chosen,Number(seconds.text)]) }
            Tool { text: qsTranslate("Piano","在此秒加拍"); enabled: seconds.acceptableInput && seconds.text.length>0; onClicked: { root.change("insert",Number(seconds.text)); root.choose(root.beats.indexOf(Number(seconds.text))) } }
            Tool { text: qsTranslate("Piano","删除所选拍"); enabled: root.chosen>=0; onClicked: { root.change("remove",root.chosen); root.choose(-1) } }
        }
        LabelText {
            objectName: "phraseVoiceHint"
            readonly property bool voiceStep: ["voices","targets"].includes(root.step)
            readonly property string problem: root.errorArea === "voices" ? root.inlineError : ""
            visible: root.guided && (voiceStep || problem.length > 0)
            text: problem + (voiceStep ? " " + root.missing[root.step] : ""); color: root.lightTheme ? "#805426" : "#f0cc92"
        }
        Tool {
            id: adopt; objectName: "adoptV3Melody"; text: qsTranslate("Piano","采用已核旋律（23 音）")
            visible: (root.doc.known || []).length>0
            enabled: !root.session.interacting
            onClicked: root.change("adopt_v3",null)
        }
        LabelText { text: qsTranslate("Piano","点选单音或拖框批选　·　绿为已分声部，蓝为待分配，橙为待判，灰为谱外音") }
        Rectangle {
            id: roll; objectName: "phraseRoll"; Layout.fillWidth: true; implicitHeight: 120; color: "#111c26"; clip: true
            Repeater {
                model: root.shown
                delegate: Rectangle {
                    required property var modelData
                    x: root.xAt(modelData.start); y: root.yAt(modelData.pitch)
                    width: Math.max(4,root.xAt(modelData.end)-x); height: 6; radius: 2
                    color: root.doc.uncertain.indexOf(modelData.id)>=0 ? "#f3b36f" : modelData.voiceCurrent ? "#73dcbc" : root.doc.targets.indexOf(modelData.id)>=0 ? "#87afdd" : "#687585"
                    border.color: "#fafaf4"; border.width: root.picked.indexOf(modelData.id)>=0 ? 2 : 0
                }
            }
            MouseArea {
                id: box; anchors.fill: parent; preventStealing: true
                property real x0; property real y0
                onPressed: function(e) { x0=e.x; y0=e.y }
                onReleased: function(e) {
                    const tap=Math.abs(e.x-x0)<4 && Math.abs(e.y-y0)<4
                    let hits=root.shown.filter(n => root.xAt(n.start)<=Math.max(x0,e.x)+2 && Math.max(root.xAt(n.start)+4,root.xAt(n.end))>=Math.min(x0,e.x)-2 && root.yAt(n.pitch)<=Math.max(y0,e.y)+2 && root.yAt(n.pitch)+6>=Math.min(y0,e.y)-2)
                    if (tap) hits.sort((a,b)=>Math.abs(root.yAt(a.pitch)+3-e.y)-Math.abs(root.yAt(b.pitch)+3-e.y))
                    root.picked=(tap ? hits.slice(0,1) : hits).map(n=>n.id)
                }
            }
            Rectangle { visible: box.pressed; x: Math.min(box.x0,box.mouseX); y: Math.min(box.y0,box.mouseY); width: Math.abs(box.mouseX-box.x0); height: Math.abs(box.mouseY-box.y0); color: "#3375d9c1"; border.color: "#c2eee1" }
        }
        Flow {
            Layout.fillWidth: true; spacing: 5
            Tool { objectName: "phraseFilter"; text: root.targetsOnly ? qsTranslate("Piano","仅看出谱音 ▾") : qsTranslate("Piano","显示全部音 ▾"); onClicked: { root.targetsOnly=!root.targetsOnly; root.picked=[] } }
            Repeater {
                model: ["旋律","内声","待判","移出谱面"]
                Tool { required property string modelData; text: qsTranslate("Piano",modelData); objectName: "phraseRole"+modelData; enabled: root.picked.length>0; onClicked: root.assign(modelData) }
            }
        }
        LabelText {
            text: {
                if (root.picked.length===1) {
                    let n=root.shown.find(note=>note.id===root.picked[0])
                    if (n) return n.id+"　MIDI "+n.pitch+"　"+n.start.toFixed(3)+" – "+n.end.toFixed(3)+qsTranslate("Piano"," 秒　")+(root.doc.uncertain.indexOf(n.id)>=0 ? qsTranslate("Piano","待判") : n.voiceCurrent ? root.doc.voices[n.id] : qsTranslate("Piano","声部待核"))
                }
                if (root.picked.length) return qsTranslate("Piano","已选 ")+root.picked.length+qsTranslate("Piano"," 音")
                if ((root.doc.known || []).length) return qsTranslate("Piano","V3 已核旋律 ")+root.doc.known.length+qsTranslate("Piano"," 音。点「仅看出谱音」可查看谱外音及橙色待判音。")
                return qsTranslate("Piano","显示全部音后可选取要出谱的音。")
            }
        }
    }
}
