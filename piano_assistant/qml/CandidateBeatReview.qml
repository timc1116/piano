import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native

WorkspaceDialog {
    id: dialog
    objectName: "candidateBeatReview"
    lightTheme: true
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(540,(Overlay.overlay?.width || 560)-24)
    title: qsTranslate("Piano","节拍对听")
    standardButtons: Dialog.NoButton
    property string candidateId: ""
    property string candidateName: ""
    readonly property var s: workspace.state
    readonly property var review: s.candidateBeat?.candidate===candidateId ? s.candidateBeat : ({})
    property bool advanced: false
    property bool filled: false
    property bool tempoEdited: false
    property var taps: []
    property bool tapping: false
    property bool tapComplete: false
    property real tapScale: 1
    property var previous: ({})
    readonly property int previousDenominator: previous.denominator || (previous.meter===6 ? 8 : 4)
    readonly property var previousGroups: previous.grouping || meterGroups(previous.meter || 1,previousDenominator)[0]
    readonly property real previousScale: unitScale(previous.tap_unit || tapChoices(previousDenominator,previousGroups)[0])
    property bool reviewingExisting: false
    readonly property int numerator: meter.currentIndex===4 ? customNumerator.value : [0,3,4,6][meter.currentIndex]
    readonly property int denominator: meter.currentIndex===4 ? [2,4,8][customDenominator.currentIndex] : meter.currentIndex===3 ? 8 : 4
    readonly property var groupOptions: meterGroups(numerator || 1,denominator)
    readonly property var groups: groupOptions[beatGroup.currentIndex] || groupOptions[0]
    readonly property var unitOptions: tapChoices(denominator,groups)
    readonly property string currentUnit: unitOptions[tapUnit.currentIndex] || unitOptions[0]
    function meterGroups(n,d) {
        if (d!==8) return [Array(n).fill(1)]
        if (n===5) return [[2,3],[3,2]]
        if (n===7) return [[2,2,3],[2,3,2],[3,2,2]]
        if (n%3===0) return [Array(n/3).fill(3)]
        if (n%2===0) return [Array(n/2).fill(2)]
        return [Array(n).fill(1)]
    }
    function tapChoices(d,g) {
        if (d===2) return ["half"]
        if (d===4) return ["quarter"]
        if (g.every(i=>i===3)) return ["dotted-quarter","eighth"]
        if (g.every(i=>i===2)) return ["quarter","eighth"]
        return ["eighth"]
    }
    function unitScale(u) { return u==="half" ? 2 : u==="dotted-quarter" ? 1.5 : u==="eighth" ? .5 : 1 }
    function unitLabel(u) {
        if (u==="half") return qsTranslate("Piano","每下：一个二分音符")
        if (u==="dotted-quarter") return qsTranslate("Piano","每下：一大拍（附点四分）")
        if (u==="eighth") return qsTranslate("Piano","每下：一个八分音符")
        return qsTranslate("Piano","每下：一个四分音符")
    }
    function meterEdited() {
        pickup.currentIndex=0; beatGroup.currentIndex=0; tapUnit.currentIndex=0
        setTapScale(unitScale(currentUnit))
    }
    function setTapScale(scale) {
        if (tapScale!==scale && Number.isFinite(n(bpm)))
            bpm.text=String(Number((n(bpm)*tapScale/scale).toFixed(6)))
        tapScale=scale
        taps=[]; tapComplete=false; tapping=false
    }
    function tapAction() {
        const position = workspace.candidateBeatTapPosition()
        if (!tapping || tapComplete || position < 0) {
            taps=[]; tapping=true; tapComplete=false
            workspace.listenCandidateBeats(candidateId,settings(true),false)
            return
        }
        tap(position)
    }
    function playPreview(withBeat) {
        tapping=false
        workspace.listenCandidateBeats(candidateId,settings(true),withBeat)
    }
    function tap(now) {
        let seq=taps
        if (seq.length && (now-seq[seq.length-1]<240*tapScale || now-seq[seq.length-1]>1720*tapScale)) seq=[]
        taps=seq.concat([now]).slice(-5)
        if (taps.length<4) return
        let intervals=taps.slice(1).map((e,i)=>e-taps[i]).sort((a,b)=>a-b)
        let median=intervals[Math.floor(intervals.length/2)]
        if (intervals[0]<median*.78 || intervals[intervals.length-1]>median*1.22) return
        tempoEdited=true
        bpm.text=String(Number((60000/median).toFixed(1)))
        tapComplete=true
        tapping=false
        workspace.stop()
    }
    signal saveRequested(string target,string candidate)
    function begin(id,label,binding) {
        tapScale=1; tapUnit.currentIndex=0
        bpm.text="120"; tempoEdited=false; firstBeat.text=""; meter.currentIndex=0; pickup.currentIndex=0
        customNumerator.value=5; customDenominator.currentIndex=2; beatGroup.currentIndex=0
        advanced=false; filled=false; taps=[]; tapping=false; tapComplete=false
        candidateId=id; candidateName=label
        reviewingExisting = !!binding
        previous = binding?.clock ? Object.assign({meter:binding.meter},binding.clock) : ({})
        if (previous.bpm && previous.meter>=1 && previous.meter<=12 && [2,4,8].includes(previousDenominator)) {
            meter.currentIndex=previous.meter===3 && previousDenominator===4 ? 1 :
                previous.meter===4 && previousDenominator===4 ? 2 : previous.meter===6 && previousDenominator===8 ? 3 : 4
            if (meter.currentIndex===4) {
                customNumerator.value=previous.meter
                customDenominator.currentIndex=[2,4,8].indexOf(previousDenominator)
            }
            beatGroup.currentIndex=Math.max(0,groupOptions.findIndex(g=>g.join("+")===previousGroups.join("+")))
            tapUnit.currentIndex=Math.max(0,unitOptions.indexOf(previous.tap_unit))
            tapScale=unitScale(currentUnit)
            bpm.text=String(previous.bpm)
            firstBeat.text=String(previous.first)
            pickup.currentIndex=previous.pickup
            tempoEdited=true
        }
        open()
        workspace.detectCandidateBeats(id)
    }
    function n(field) {return field.text.trim()==="" ? NaN : Number(field.text)}
    readonly property bool tempoValid: n(bpm)*tapScale >= 35 && n(bpm)*tapScale <= 250
    readonly property bool formalReady: numerator>0 && tempoValid && Number.isFinite(n(firstBeat))
    readonly property bool changedClock: !previous.bpm || previous.meter!==numerator || previousDenominator!==denominator
        || previousGroups.join("+")!==groups.join("+")
        || Math.abs(previous.bpm*previousScale-n(bpm)*tapScale)>1e-7 || Math.abs(previous.first-n(firstBeat))>1e-7
        || previous.pickup!==pickup.currentIndex
    function settings(preview) {
        return JSON.stringify({
            bpm:n(bpm), first: preview && !Number.isFinite(n(firstBeat)) ? (review.pulse || 0) : n(firstBeat),
            meter: numerator,
            denominator: denominator,
            grouping: groups,
            tap_unit: currentUnit,
            accent: Number.isFinite(n(firstBeat)),
            pickup: meter.currentIndex>0 && (!preview || Number.isFinite(n(firstBeat))) ? pickup.currentIndex : 0,
            confirmed: !preview
        })
    }
    onReviewChanged: if (!filled && review.status==="candidate" && review.bpm) {
        filled=true
        if (!tempoEdited) bpm.text=String(Number((review.bpm/tapScale).toFixed(2)))
    }
    onClosed: workspace.cancelCandidateBeatReview()
    Connections {
        target: workspace
        function onProjectOpened() { dialog.close() }
    }
    Native.FileDialog {
        id: destination
        objectName: "candidateBeatDestination"
        fileMode: Native.FileDialog.SaveFile
        defaultSuffix: "piano"
        nameFilters: ["Piano (*.piano)"]
        title: qsTranslate("Piano","保存节拍副本")
        property string frozen: ""
        onAccepted: if (dialog.visible && dialog.review.candidate===dialog.candidateId && !dialog.s.busy) {
            dialog.saveRequested(selectedFile.toString(),dialog.candidateId)
            workspace.saveCandidateBeats(dialog.candidateId,frozen,selectedFile.toString())
        }
    }
    contentItem: ColumnLayout {
        spacing: 9
        Label {
            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
            text: dialog.candidateName.replace(/-suno-api\.io-(\d+)$/, "  /  $1"); font.bold: true; font.pixelSize: 17
        }
        Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: dialog.s.busy ? dialog.s.task
                : dialog.review.problem==="early" ? qsTranslate("Piano","首拍前已有声音，请提前首拍或补上弱起。")
                : dialog.review.problem==="destination" ? qsTranslate("Piano","请换一个新的项目文件名。")
                : dialog.review.problem==="settings" ? qsTranslate("Piano","请检查速度、拍号和首拍。")
                : dialog.review.problem==="playback" ? qsTranslate("Piano","对听暂时无法播放。")
                : dialog.tapComplete ? qsTranslate("Piano","已测到试听速度，可以对听。")
                : dialog.review.status==="saved" ? qsTranslate("Piano","沿用现有速度，可直接选拍号，也可先试听。")
                : dialog.review.status==="weak" ? qsTranslate("Piano","跟着音乐点四下，不用猜速度。")
                : qsTranslate("Piano","先对听，再选拍号和第一拍。")
        }
        RowLayout {
            Layout.fillWidth: true
            ComboBox {
                id: meter; objectName:"candidateBeatMeter"
                Layout.preferredWidth: 170
                model: [qsTranslate("Piano","选择拍号"),"3/4","4/4","6/8",qsTranslate("Piano","自定义拍号")]
                onActivated: dialog.meterEdited()
                enabled: !dialog.s.busy
            }
            ComboBox {
                id: tapUnit; objectName:"candidateBeatTapUnit"
                visible: dialog.unitOptions.length>1
                Layout.fillWidth: true; Layout.preferredWidth: 230
                model: dialog.unitOptions.map(dialog.unitLabel)
                onActivated: dialog.setTapScale(dialog.unitScale(dialog.currentUnit))
                enabled: !dialog.s.busy
            }
            Label {
                visible: dialog.unitOptions.length===1
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: dialog.unitLabel(dialog.currentUnit)
            }
        }
        RowLayout {
            visible: meter.currentIndex===4
            Label { text: qsTranslate("Piano","每小节") }
            SpinBox {
                id: customNumerator; objectName: "candidateBeatNumerator"
                from: 1; to: 12; value: 5
                Layout.minimumWidth: 100; Layout.preferredWidth: 120
                enabled: !dialog.s.busy
                onValueModified: dialog.meterEdited()
                Accessible.name: qsTranslate("Piano","拍号上方数字")
            }
            Label { text: "/" }
            ComboBox {
                id: customDenominator; objectName: "candidateBeatDenominator"
                model: ["2","4","8"]; currentIndex: 2
                Layout.minimumWidth: 55; Layout.preferredWidth: 62
                enabled: !dialog.s.busy
                onActivated: dialog.meterEdited()
                Accessible.name: qsTranslate("Piano","拍号下方数字")
            }
            Label { visible: beatGroup.visible; text: qsTranslate("Piano","分组") }
            ComboBox {
                id: beatGroup; objectName: "candidateBeatGrouping"
                visible: dialog.groupOptions.length>1
                Layout.minimumWidth: 70; Layout.preferredWidth: 102
                model: dialog.groupOptions.map(g=>g.join("+"))
                enabled: !dialog.s.busy
                onActivated: dialog.setTapScale(dialog.unitScale(dialog.currentUnit))
                Accessible.name: qsTranslate("Piano","每小节节拍分组")
            }
        }
        StudioButton {
            objectName: "candidateBeatTap"; marked: dialog.review.status==="weak" && !dialog.tapComplete && !dialog.formalReady
            visible: dialog.review.status==="weak" || dialog.reviewingExisting || dialog.advanced
            enabled: !dialog.s.busy && dialog.tempoValid
            text: dialog.tapping && dialog.s.trackPlaying==="candidate-beat"
                ? qsTranslate("Piano","跟着音乐点这里（%1 下）").arg(dialog.taps.length)
                : dialog.tapComplete ? qsTranslate("Piano","重新打拍子")
                : qsTranslate("Piano","跟着音乐打拍子")
            onClicked: dialog.tapAction()
        }
        RowLayout {
            visible: dialog.tapping || dialog.tapComplete
            spacing: 6
            Repeater { model: 4; Rectangle {
                required property int index
                Layout.preferredWidth: 16; Layout.preferredHeight: 5; radius: 2
                color: index<Math.min(4,dialog.taps.length) ? "#245950" : "#d5d8ce"
            } }
        }
        RowLayout {
            StudioButton {
                objectName: "candidateBeatDry"; outline: true
                enabled: !dialog.s.busy && dialog.tempoValid
                text: qsTranslate("Piano","只听音乐")
                onClicked: dialog.playPreview(false)
            }
            StudioButton {
                objectName: "candidateBeatWet"; outline: true
                enabled: !dialog.s.busy && dialog.tempoValid
                text: qsTranslate("Piano","加上节拍")
                onClicked: dialog.playPreview(true)
            }
            StudioButton {
                visible: dialog.s.trackPlaying==="candidate-beat"
                text: qsTranslate("Piano","停止")
                onClicked: { dialog.tapping=false; workspace.stop() }
            }
        }
        Label {
            visible: dialog.review.previewStart!==undefined
            Layout.fillWidth: true
            text: qsTranslate("Piano","两版均从 %1 秒试听").arg((dialog.review.previewStart||0).toFixed(2))
        }
        Rectangle { Layout.fillWidth:true; Layout.preferredHeight:1; color:"#dedfd5" }
        Label { font.bold:true; text: qsTranslate("Piano","确认第一拍") }
        RowLayout {
            Layout.fillWidth:true
            StudioButton {
                visible: dialog.s.trackPlaying==="candidate-beat"
                text: qsTranslate("Piano","把这里设为第一拍")
                onClicked: firstBeat.text=String(Number((workspace.position+(dialog.review.previewStart || 0)).toFixed(3)))
            }
            Label {
                visible: Number.isFinite(dialog.n(firstBeat))
                text: qsTranslate("Piano","已设置第一拍")
                color:"#36544a"
            }
        }
        StudioButton {
            text: qsTranslate("Piano","微调节拍")
            onClicked: dialog.advanced=!dialog.advanced
        }
        RowLayout {
            visible: dialog.advanced
            Label { text: qsTranslate("Piano","节拍速度（BPM）") }
            TextField { id:bpm; objectName:"candidateBeatBpm"; Layout.preferredWidth:72; enabled: !dialog.s.busy; onTextEdited:dialog.tempoEdited=true }
            Label { text: qsTranslate("Piano","第一拍（秒）") }
            TextField { id:firstBeat; objectName:"candidateBeatFirst"; Layout.preferredWidth:72; enabled: !dialog.s.busy; placeholderText:"0.00" }
        }
        RowLayout {
            visible: dialog.advanced
            StudioButton {
                text: "−0.05s"
                onClicked: firstBeat.text=Math.max(0,(dialog.n(firstBeat)||0)-.05).toFixed(3)
            }
            StudioButton {
                text: "+0.05s"
                onClicked: firstBeat.text=((dialog.n(firstBeat)||0)+.05).toFixed(3)
            }
            ComboBox {
                id: pickup; objectName: "candidateBeatPickup"
                model: [qsTranslate("Piano","无弱起")].concat(Array.from({length:Math.max(0,dialog.numerator-1)},(_,k)=>
                    qsTranslate("Piano",dialog.denominator===8 ? "弱起：%1 个八分音符" : dialog.denominator===2 ? "弱起：%1 个二分音符" : "弱起：%1 个四分音符").arg(k+1)))
            }
        }
        RowLayout {
            Layout.fillWidth:true
            Item { Layout.fillWidth:true }
            StudioButton { text: qsTranslate("Piano","关闭"); outline:true; onClicked:dialog.close() }
            StudioButton {
                objectName: "candidateBeatSave"; marked: dialog.formalReady && dialog.changedClock
                enabled: !dialog.s.busy && dialog.formalReady && dialog.changedClock
                text: qsTranslate("Piano","确认并继续")
                onClicked: {destination.frozen=dialog.settings(false);destination.open()}
            }
        }
        Label {
            visible: dialog.reviewingExisting
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: qsTranslate("Piano","原谱保留。另存后用现有节拍重新划小节，再生成新谱。")
        }
    }
}
