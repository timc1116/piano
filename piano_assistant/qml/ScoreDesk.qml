import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native

Rectangle {
    id: desk; color: "#f7f4ed"
    objectName: "scoreDesk"
    signal chooseCandidate(string candidate)
    signal originalScore()
    signal reviewCopy(string target, string candidate)
    palette: WorkspacePalette { lightTheme: true }
    property var s: workspace.state
    property string candidateId: ""
    property bool preferSolo: true
    readonly property var candidate: s.mixes.find(row=>row.id===candidateId)
    readonly property bool selectedBinding: !!candidate && s.duet.candidate===candidateId
    readonly property bool separationSupported: !!candidate && !!(candidate.songId || candidate.separationSongId)
    readonly property var sep: s.separation?.candidate===candidateId ? s.separation : ({})
    readonly property bool editable: !!candidate && !s.busy && !s.dirty && !s.saved
    readonly property bool stale: !!s.duetIssue && !available.length
    readonly property var options: [{id:"original",label:qsTranslate("Piano","原演奏")}].concat(s.mixes)
    function mainAction() {
        const wantedExport = !!available.length
        workspace.refreshScore()
        if (wantedExport && variantActive) {
            if (variantReady)
                workspace.exportNotationVariant(notationPart,targetKey,jianpu ? "jianpu" : "staff")
            return
        }
        if (available.length) {
            exports.bound=candidateId
            let selected=desk.available.findIndex(row=>row.key===desk.keys[desk.part])
            outputPart.currentIndex=soloKey(desk.keys[desk.part]) ? selected+1 : 0
            outputFormat.currentIndex=0; exports.open()
        } else if (!wantedExport && ready) {
            preferSolo=true
            workspace.reviewDuet(candidateId,"generateFull",0)
        }
    }
    readonly property bool dynamicParts: s.duet.schema === "candidate-stems-v1"
    readonly property var rows: selectedBinding ? s.duetRows : []
    function soloKey(key) { return !!key && key.indexOf("Standalone-Piano-")===0 }
    readonly property var aligned: available.filter(row=>!soloKey(row.key))
    readonly property bool soloSelected: soloKey(keys[part])
    readonly property string scoreTitle: candidate?.coverVersion ? candidate.label : s.duet.title || ""
    readonly property var names: rows.map(r=>r.label)
    readonly property var keys: rows.map(r=>r.key)
    readonly property var available: selectedBinding ? rows.filter(r=>!!s.duetPages[r.key]) : []
    readonly property var blockedTracks: dynamicParts && selectedBinding ? rows.filter(r=>r.key!=="Ensemble" && !r.ready) : []
    readonly property bool allListenOnly: blockedTracks.length>0 && blockedTracks.length===rows.length-1
        && blockedTracks.every(r=>r.reason==="combined")
    onKeysChanged: if (part >= keys.length) part = 0
    property int part: 0
    property real zoom: 1
    property bool jianpu: false
    property string staffKey: ""
    property string jianpuKey: ""
    property string jianpuPart: ""
    readonly property string targetKey: jianpu ? jianpuKey : staffVariantSupported ? staffKey : ""
    readonly property string notationPart: jianpu ? (jianpuPart || "@melody") : (keys[part] || "")
    readonly property var jianpuChoices: aligned.filter(r=>r.key!=="Ensemble")
    readonly property bool staffVariantSupported: jianpuChoices.some(r=>r.key===keys[part])
    function chooseKey(key) { if (jianpu) jianpuKey=key; else staffKey=key }
    readonly property var keyNames: ["","C","Db","D","Eb","E","F","F#","G","Ab","A","Bb","B"]
    readonly property bool variantActive: jianpu || targetKey!==""
    readonly property var variant: s.notationVariant || ({})
    readonly property bool matchingVariant: variant.part===notationPart && variant.target===targetKey
        && variant.language===workspace.language && variant.allowDraft===jianpu
    readonly property bool variantReady: matchingVariant && variant.status==="ready"
    readonly property bool melodyCandidate: notationPart==="@melody" ? jianpuChoices.length>0
         : notationPart!=="Ensemble" && jianpuChoices.some(r=>r.key===notationPart)
    readonly property var pages: !selectedBinding ? [] : !variantActive ? s.duetPages[keys[part]] || []
         : variantReady ? [jianpu ? variant.jianpu : variant.staff] : []
    function prepareNotation() {
        if (visible && variantActive && melodyCandidate && !s.busy && !matchingVariant)
            workspace.prepareNotationVariant(candidateId,notationPart,targetKey,jianpu)
    }
    function selectDefaultPart() {
        if (!preferSolo) return
        const solo=keys.findIndex(key=>soloKey(key) && available.some(row=>row.key===key))
        if (solo>=0) { part=solo; preferSolo=false }
    }
    onAvailableChanged: {
        Qt.callLater(selectDefaultPart)
        if (jianpuPart && available.length && !jianpuChoices.some(r=>r.key===jianpuPart))
            jianpuPart=""
        Qt.callLater(prepareNotation)
    }
    onPartChanged: Qt.callLater(prepareNotation)
    onJianpuChanged: Qt.callLater(prepareNotation)
    onJianpuPartChanged: Qt.callLater(prepareNotation)
    onTargetKeyChanged: Qt.callLater(prepareNotation)
    readonly property bool timingPending: selectedBinding && !!s.duet.timing_pending
    readonly property int meterTarget: s.duet.meter===3 ? 6 : 3
    readonly property int meterDenominator: s.duet.clock?.denominator || (s.duet.clock?.tap_unit && s.duet.meter===6 ? 8 : 4)
    readonly property string meterText: (s.duet.meter || 0)+"/"+meterDenominator
    readonly property bool quickMeter: desk.editable && desk.selectedBinding && !!desk.available.length
        && s.duet.clock?.schema==="candidate-beat-review-v1" && (s.duet.meter===3 && meterDenominator===4
            || s.duet.meter===6 && meterDenominator===8 && s.duet.clock.pickup%2===0)
    readonly property bool ready: selectedBinding && !timingPending && (dynamicParts
        ? rows.some(r=>r.key !== "Ensemble" && r.ready)
        : !!s.trackPeaks.piano?.length && !!s.trackPeaks.violin?.length)
    onVisibleChanged: if (visible) { workspace.refreshScore(); Qt.callLater(prepareNotation) } else { exports.close(); separation.close(); paidSplit.close() }
    onCandidateIdChanged: { preferSolo=true; exports.close(); separation.close(); paidSplit.close(); separation.versionSelected=false; part=0; staffKey=""; jianpuKey=""; jianpuPart=""; jianpu=false; paper.contentY=0 }
    CandidateBeatReview {
        id: beatReview
        onSaveRequested: (target,candidate)=>desk.reviewCopy(target,candidate)
    }
    Connections {
        target: workspace
        function onLanguageChanged() { Qt.callLater(desk.prepareNotation) }
        function onMeterCopyOpening(path, candidate) { if (desk.visible) desk.reviewCopy(path,candidate) }
    }
    Native.FileDialog {
        id: meterSave
        objectName: "scoreMeterSave"
        title: qsTranslate("Piano","另存新拍号副本")
        fileMode: Native.FileDialog.SaveFile
        defaultSuffix: "piano"
        nameFilters: ["Piano (*.piano)"]
        property string candidate: ""
        property int meter: 0
        onAccepted: if (desk.candidateId===candidate && desk.meterTarget===meter && desk.quickMeter)
            workspace.saveScoreMeter(candidate,meter,selectedFile.toString())
    }
    StemEditor {
        id: wizard; showTiming: desk.timingPending
        onSaveRequested: (url, candidate) => desk.reviewCopy(url,candidate)
        onAdvanced: profileFile.open()
    }
    Native.FileDialog {
        id: profileFile; nameFilters: ["JSON (*.json)"]; title: qsTranslate("Piano","关联分轨校对资料")
        onAccepted: if (wizard.activeCandidate && desk.candidateId===wizard.candidateId)
            workspace.bindDuet(wizard.candidateId,selectedFile.toString())
    }
    function startSplit() {
        separation.bound = candidateId
        separation.armed = true
        separation.open()
        workspace.checkLocalSeparation(candidateId)
    }
    function finishLookup() {
        if (!visible || !separation.visible || !separation.armed || separation.bound!==candidateId || s.busy)
            return
        if (sep.status==="ready" && sep.groups.length===1) {
            separation.armed=false
            const group=sep.groups[0]
            workspace.fetchSeparation(candidateId,group.batch,group.version)
        } else if (sep.status==="quote") {
            separation.armed=false
            paidSplit.bound=candidateId
            paidSplit.amount=sep.price
            separation.close()
            paidSplit.open()
        }
    }
    Connections {
        target: workspace
        function onChanged() { Qt.callLater(desk.finishLookup) }
        function onSeparatedTracksReady(ident, tracks) {
            if (desk.visible && separation.visible && desk.candidateId===ident) {
                separation.close()
                wizard.openRecovered(ident,tracks)
            }
        }
    }
    WorkspaceDialog {
        id: separation; objectName: "scoreSeparation"; lightTheme: true; modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(500,desk.width-24)
        title: qsTranslate("Piano","准备乐谱")
        standardButtons: Dialog.Close
        property bool versionSelected: false
        property bool armed: false
        property string bound: ""
        property bool detailsOpen: false
        onOpened: { versionSelected=false; detailsOpen=false; sepGroup.currentIndex=0 }
        onClosed: { armed=false; workspace.cancelSeparationPreview() }
        readonly property var groups: desk.sep.groups || []
        readonly property var chosenGroup: groups[sepGroup.currentIndex-1]
        readonly property var comparable: groups.length<2 ? [] : ["Keyboard","Strings","Bass","Guitar","Woodwinds","Brass","Vocals","Instrumental"].filter(role => groups.every(g=>g.tracks.filter(t=>t.role===role).length===1))
        function roleName(role) {
            const names={"Backing Vocals":qsTranslate("Piano","和声人声"),"Drums":qsTranslate("Piano","鼓组"),"Percussion":qsTranslate("Piano","打击乐"),"Synth":qsTranslate("Piano","合成器"),"FX":qsTranslate("Piano","音效"),"Keyboard":qsTranslate("Piano","键盘类"),"Strings":qsTranslate("Piano","弦乐类"),"Bass":qsTranslate("Piano","低音类"),"Guitar":qsTranslate("Piano","吉他类"),"Woodwinds":qsTranslate("Piano","木管类"),"Brass":qsTranslate("Piano","铜管类"),"Vocals":qsTranslate("Piano","人声"),"Instrumental":qsTranslate("Piano","伴奏")}
            return names[role] || role
        }
        contentItem: ColumnLayout {
            spacing: 8
            Label { text: desk.candidate?.label || ""; Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                objectName: "splitStatus"
                text: (!desk.s.busy && desk.s.stemSetupError) || (desk.s.busy ? ((desk.sep.total || 0)>0 ? qsTranslate("Piano","已取回 %1 / %2 轨").arg(desk.sep.completed).arg(desk.sep.total) : qsTranslate("Piano","正在处理分轨…"))
                    : desk.sep.status==="ready" ? (separation.groups.length>1 ? qsTranslate("Piano","选择一组分轨") : "")
                    : desk.sep.status==="local-missing" ? qsTranslate("Piano","本机没有可用分轨。")
                    : desk.sep.status==="no-quote" ? qsTranslate("Piano","无法核价，未下单。")
                    : desk.sep.status==="unverified" || desk.sep.status==="reconcile" ? qsTranslate("Piano","分轨归属待核对。")
                    : desk.sep.status==="lookup-error" ? qsTranslate("Piano","暂时查不到原单。")
                    : desk.sep.status==="unknown" ? qsTranslate("Piano","原单受理状态未知。")
                    : desk.sep.status==="accepted" || desk.sep.status==="pending" ? qsTranslate("Piano","原单还在处理。")
                    : "")
                visible: text !== ""
            }
            ProgressBar {
                objectName: "splitProgress"
                visible: desk.s.busy
                Layout.fillWidth: true
                from: 0; to: Math.max(1,desk.sep.total||0)
                value: desk.sep.completed||0
                indeterminate: !(desk.sep.total>0) && !desk.s.reducedMotion
                Accessible.name: qsTranslate("Piano","分轨处理进度")
            }
            ComboBox {
                id: sepGroup; objectName: "scoreSeparationGroup"; Layout.fillWidth: true
                visible: desk.sep.status==="ready" && desk.sep.groups.length>1
                model: [qsTranslate("Piano","请选择分轨版本")].concat((desk.sep.groups || []).map((g,i)=>qsTranslate("Piano","分轨组 %1 · 版本 %2 · %3 轨").arg(i+1).arg(g.version+1).arg(g.count)))
                currentIndex: 0
                onActivated: (index)=>{ separation.versionSelected=index>0; workspace.cancelSeparationPreview() }
            }
            StudioButton {
                objectName: "splitDetails"; outline: true
                visible: sepGroup.visible
                text: separation.detailsOpen ? qsTranslate("Piano","收起详情") : qsTranslate("Piano","对听与详情")
                onClicked: { separation.detailsOpen=!separation.detailsOpen; if (!separation.detailsOpen) workspace.cancelSeparationPreview() }
            }
            Label {
                objectName: "splitGroupTracks"
                visible: separation.detailsOpen && !!separation.chosenGroup
                Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
                text: qsTranslate("Piano","服务商标记：%1").arg(separation.chosenGroup?.tracks.map(t=>separation.roleName(t.role || t.label)).join(" · ") || "")
            }
            Label {
                visible: separation.detailsOpen && sepGroup.visible
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: separation.comparable.length
                    ? qsTranslate("Piano","版本号不是质量排名。同一轨试听开头最多 15 秒，可比较杂音、串音和连贯度。")
                    : qsTranslate("Piano","版本号不是质量排名。目前没有能逐组对应的轨道供短试听。")
            }
            RowLayout {
                visible: separation.detailsOpen && !!separation.chosenGroup && separation.comparable.length>0
                ComboBox {
                    id: compareStemRole; objectName: "compareStemRole"
                    model: separation.comparable.map(role=>separation.roleName(role))
                    onActivated: workspace.cancelSeparationPreview()
                }
                StudioButton {
                    objectName: "splitGroupPreview"; outline: true
                    enabled: desk.editable
                    text: desk.s.trackPlaying==="stem-preview" ? qsTranslate("Piano","停止试听") : qsTranslate("Piano","试听这组")
                    onClicked: {
                        if (desk.s.trackPlaying==="stem-preview") {workspace.cancelSeparationPreview();return}
                        const g=separation.chosenGroup
                        const role=separation.comparable[compareStemRole.currentIndex]
                        if (g && role) workspace.previewSeparation(desk.candidateId,g.batch,g.version,role)
                    }
                }
            }
            StudioButton {
                objectName: "scoreSeparationAction"; marked: true; visible: !desk.s.busy && (desk.sep.status!=="ready" || desk.sep.groups.length>1 || !!desk.s.stemSetupError)
                enabled: desk.editable && (!sepGroup.visible || separation.versionSelected && sepGroup.currentIndex>0)
                text: desk.sep.status==="ready" ? (!!desk.s.stemSetupError ? qsTranslate("Piano","重取分轨") : qsTranslate("Piano","取回这组分轨"))
                    : desk.sep.status==="local-missing" ? qsTranslate("Piano","查询此版本分轨")
                    : ["unknown","accepted","reconcile","unverified","pending","lookup-error"].includes(desk.sep.status) ? qsTranslate("Piano","查询原单") : qsTranslate("Piano","查询此版本分轨")
                onClicked: {
                    if (desk.sep.status==="ready") {
                        const group=desk.sep.groups[sepGroup.visible ? sepGroup.currentIndex-1 : 0]
                        if (group) workspace.fetchSeparation(desk.candidateId,group.batch,group.version)
                    } else { separation.armed=true; workspace.checkSeparation(desk.candidateId,false) }
                }
            }
            StudioButton {
                text: qsTranslate("Piano","关联已有本地分轨"); enabled: desk.editable
                visible: !desk.s.busy && (separation.detailsOpen || desk.sep.status==="local-missing" || !!desk.s.stemSetupError)
                onClicked: {separation.close();wizard.start(desk.candidateId)}
            }
        }
    }
    WorkspaceDialog {
        id: paidSplit; objectName: "paidSplit"; lightTheme: true; modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420,desk.width-24)
        title: qsTranslate("Piano","确认分轨一次")
        standardButtons: Dialog.Cancel
        property string bound: ""
        property string amount: ""
        contentItem: ColumnLayout {
            Label { text: desk.candidate?.label || ""; Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTranslate("Piano","由 suno-api.io 分轨一次，预计 ¥%1。不会重新上传录音。").arg(paidSplit.amount)
            }
            StudioButton {
                objectName: "paidSplitConfirm"; marked: true
                text: qsTranslate("Piano","确认分轨一次")
                enabled: desk.editable && paidSplit.bound===desk.candidateId && desk.sep.status==="quote" && paidSplit.amount===desk.sep.price
                onClicked: {
                    const candidate=paidSplit.bound
                    paidSplit.close()
                    separation.bound=candidate
                    separation.armed=true
                    separation.open()
                    workspace.checkSeparation(candidate,true)
                }
            }
        }
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 12
        Label { text: qsTranslate("Piano","乐谱"); font.pixelSize: 28; font.weight: Font.DemiBold; color: "#263b33" }
        RowLayout {
            Layout.fillWidth: true
            ComboBox {
                objectName: "scoreSource"
                model: desk.options; textRole: "label"; valueRole: "id"
                Layout.fillWidth: true; Layout.minimumWidth: 140
                currentIndex: Math.max(0,desk.options.findIndex(row=>row.id===desk.candidateId))
                enabled: !desk.s.busy && desk.s.loaded
                Accessible.name: qsTranslate("Piano","乐谱来源")
                onActivated: (index) => desk.chooseCandidate(desk.options[index].id)
            }
            StudioButton {
                objectName: "scorePrimary"; marked: true
                visible: desk.ready || desk.available.length>0
                text: !desk.available.length ? qsTranslate("Piano","生成乐谱")
                    : desk.variantActive ? (desk.jianpu ? qsTranslate("Piano","导出简谱 SVG") : qsTranslate("Piano","导出移调 MusicXML"))
                    : qsTranslate("Piano","导出乐谱")
                enabled: !desk.s.busy && (!desk.available.length || !desk.variantActive || desk.variantReady)
                onClicked: desk.mainAction()
            }
        }
        RowLayout {
            visible: !!desk.candidate
            StudioButton {
                objectName: "scoreStaffMode"; marked: !desk.jianpu
                enabled: !desk.s.busy
                text: qsTranslate("Piano","五线谱"); onClicked: desk.jianpu=false
            }
            StudioButton {
                objectName: "scoreJianpuMode"; marked: desk.jianpu
                enabled: !desk.s.busy
                text: qsTranslate("Piano","简谱"); onClicked: desk.jianpu=true
            }
            Label { text: qsTranslate("Piano","目标调"); color:"#475d53" }
            ComboBox {
                objectName: "scoreTransposeKey"
                model: [qsTranslate("Piano","原调"),"C","D♭","D","E♭","E","F","F♯","G","A♭","A","B♭","B"]
                currentIndex: desk.keyNames.indexOf(desk.targetKey)
                enabled: !desk.s.busy && (desk.jianpu || desk.staffVariantSupported)
                onActivated: i=>desk.chooseKey(desk.keyNames[i])
                Accessible.name: qsTranslate("Piano","目标调")
            }
            StudioButton {
                objectName: "scoreTransposeReset"
                text: qsTranslate("Piano","还原")
                visible: desk.targetKey!==""
                enabled: !desk.s.busy
                onClicked: desk.chooseKey("")
            }
            ComboBox {
                objectName: "jianpuPartChoice"
                visible: desk.jianpu && desk.jianpuChoices.length>1
                enabled: !desk.s.busy
                Layout.preferredWidth: 150; Layout.minimumWidth: 90
                model: [qsTranslate("Piano","自动选主旋律")].concat(desk.jianpuChoices.map(r=>r.label))
                currentIndex: 1+desk.jianpuChoices.findIndex(r=>r.key===desk.jianpuPart)
                onActivated: i=>desk.jianpuPart=(i>0 ? desk.jianpuChoices[i-1].key : "")
                Accessible.name: qsTranslate("Piano","简谱来源")
            }
            Item { Layout.fillWidth:true }
        }
        Label {
            visible: desk.variantReady && desk.variantActive && desk.targetKey!==""
            Layout.fillWidth:true; wrapMode:Text.Wrap; color:"#475d53"
            text: qsTranslate("Piano","1 = %1 · %2 半音。原音频与工程不变。")
                .arg(desk.variant.key || "").arg((desk.variant.offset>0?"+":"")+(desk.variant.offset || 0))
                + (desk.variant.suggestions>0 ? qsTranslate("Piano"," 绿色和弦为建议。") : "")
        }
        Label {
            objectName: "jianpuSourceLabel"
            visible: desk.jianpu && desk.variantReady
            Layout.fillWidth:true; wrapMode:Text.Wrap; color:"#475d53"
            text: (desk.variant.extracted ? qsTranslate("Piano","按钢琴上声部自动提取的主旋律草稿，不是总谱。")
                 : qsTranslate("Piano","单旋律分谱：%1").arg(desk.jianpuChoices.find(r=>r.key===desk.variant.sourcePart)?.label || ""))
        }
        RowLayout {
            visible: desk.editable && desk.selectedBinding && desk.dynamicParts && !desk.timingPending
            Label {
                visible: !!desk.s.duet.meter && !desk.soloSelected
                text: qsTranslate("Piano","当前拍号：%1").arg(desk.meterText)
                color: "#475d53"
            }
            StudioButton {
                objectName: "scoreQuickMeter"
                visible: desk.quickMeter && !desk.soloSelected
                text: qsTranslate("Piano","另存为 %1").arg(desk.meterTarget===6 ? "6/8" : "3/4")
                onClicked: {
                    meterSave.candidate=desk.candidateId
                    meterSave.meter=desk.meterTarget
                    meterSave.open()
                }
            }
            StudioButton {
                objectName: "scoreReviewBeats"
                visible: !desk.soloSelected
                text: desk.quickMeter ? qsTranslate("Piano","更多节拍设置") : qsTranslate("Piano","调整拍号与跟拍")
                onClicked: beatReview.begin(desk.candidateId,desk.candidate.label,desk.s.duet)
            }
        }
        RowLayout {
            visible: desk.available.length>0 && !desk.jianpu
            Label { text: qsTranslate("Piano","谱件"); color: "#475d53" }
            ComboBox { objectName: "scorePart"; model: desk.names; currentIndex: desk.part; Layout.fillWidth: true
                enabled: !desk.s.busy
                Accessible.name: qsTranslate("Piano","谱件")
                onActivated: (index) => {desk.part=index; paper.contentY=0} }
            StudioButton {
                objectName: "scoreReadable"
                visible: !desk.variantActive && !desk.soloSelected && desk.aligned.every(row=>desk.s.duetPages[row.key].length>0 && desk.s.duetMidiParts.includes(row.key))
                text: desk.s.duetReadable ? qsTranslate("Piano","原版记谱") : qsTranslate("Piano","易读谱")
                tip: qsTranslate("Piano","整理记谱，不改变演奏。")
                enabled: !desk.s.busy && desk.available.every(row=>desk.s.duetPages[row.key].length>0)
                onClicked: workspace.toggleReadableDuet()
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; color: "#eeece3"; clip: true
            Flickable {
                id: paper; anchors.fill: parent; anchors.margins: 10; clip: true
                contentWidth: Math.max(width,column.width,column.childrenRect.width); contentHeight: column.height
                ScrollBar.vertical: ScrollBar {}
                ScrollBar.horizontal: ScrollBar {}
                Column {
                    id: column; spacing: 12; width: (desk.jianpu ? Math.max(820,Math.min(980,paper.width*.93)) : Math.min(980,paper.width*.93))*desk.zoom
                    x: Math.max(0,(paper.width-width)/2)
                    Repeater { model: desk.pages; Rectangle {
                        required property string modelData
                        width: desk.jianpu ? Math.max(column.width,page.sourceSize.width*.82*desk.zoom) : column.width; height: page.sourceSize.width ? width*page.sourceSize.height/page.sourceSize.width : width*1.41
                        color: "#f6f3e9"
                        Image { id: page; objectName: "scorePageImage"; anchors.fill: parent; source: modelData; asynchronous: true; fillMode: Image.PreserveAspectFit }
                    } }
                }
            }
            Rectangle {
                visible: !desk.pages.length
                anchors.centerIn: parent
                width: Math.min(500,parent.width-24); height: emptyBody.implicitHeight+32
                color: "#fdfaf3"; radius: 5; border.color: "#d8d9cf"
                ColumnLayout {
                    id: emptyBody; anchors.fill: parent; anchors.margins: 16; spacing: 10
                    Label {
                        objectName: "scoreExplanation"; Layout.fillWidth: true; wrapMode: Text.Wrap
                        color: "#344e43"
                        text: desk.s.busy ? desk.s.task+"…" : !desk.s.loaded ? qsTranslate("Piano","先打开一个项目。")
                            : !desk.candidate ? qsTranslate("Piano","现在选的是原演奏。可打开原演奏记谱；要导出编配谱，请在上方选择候选。")
                            : !desk.selectedBinding ? (desk.separationSupported ? qsTranslate("Piano","优先使用已下载的分轨。")
                                                      : qsTranslate("Piano","这版还没有独立分轨。有分轨文件时可以导入。"))
                            : desk.timingPending ? qsTranslate("Piano","分轨已保存。先识别并确认节拍，再出谱。")
                            : desk.available.length && desk.variantActive ? (!desk.melodyCandidate
                                ? qsTranslate("Piano","没有可出简谱的声部，可切回五线谱。")
                                : desk.matchingVariant && desk.variant.status==="unsupported" ? qsTranslate("Piano","未找到可用主旋律。原五线谱仍在。")
                                : desk.matchingVariant && desk.variant.status==="failed" ? qsTranslate("Piano","无法显示所选谱件。可切回五线谱原调。")
                                : qsTranslate("Piano","正在准备所选谱件…"))
                             : desk.available.length ? qsTranslate("Piano","乐谱已生成，暂时无法预览。可导出 MusicXML。")
                            : desk.stale ? desk.s.duetIssue
                            : desk.ready ? qsTranslate("Piano","准备好了。点「生成乐谱」后即可预览和导出。")
                            : desk.allListenOnly ? qsTranslate("Piano","分轨已在，但都设为只听。选一条用于出谱。")
                            : desk.blockedTracks.length ? desk.blockedTracks[0].label + ": " + desk.blockedTracks[0].status
                            : qsTranslate("Piano","这版缺少可出谱的分轨。")
                    }
                    Label {
                        visible: !!desk.candidate && !desk.editable && !desk.s.busy && !desk.ready
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: "#475d53"
                        text: qsTranslate("Piano","有未保存的修改。请先另存并重开副本。")
                    }
                    StudioButton {
                        visible: desk.timingPending && desk.editable
                        text: qsTranslate("Piano","检查分轨")
                        onClicked: wizard.start(desk.candidateId)
                    }
                    StudioButton {
                        objectName: "scoreResolve"; marked: !desk.ready
                        visible: desk.s.loaded && !desk.s.busy && (!desk.candidate || !desk.ready || desk.stale)
                        enabled: !desk.candidate || desk.editable
                        text: !desk.candidate ? qsTranslate("Piano","原演奏记谱")
                            : desk.timingPending ? qsTranslate("Piano","识别节拍")
                            : desk.allListenOnly ? qsTranslate("Piano","选择出谱轨") : desk.selectedBinding ? qsTranslate("Piano","检查分轨") : desk.separationSupported ? qsTranslate("Piano","准备乐谱") : qsTranslate("Piano","关联分轨")
                        onClicked: !desk.candidate ? desk.originalScore() : desk.timingPending ? beatReview.begin(desk.candidateId,desk.candidate.label) : desk.separationSupported && !desk.selectedBinding ? desk.startSplit() : wizard.start(desk.candidateId,desk.allListenOnly)
                    }
                }
            }
        }
        Label {
            objectName: "scoreEngineLabel"
            visible: desk.available.length>0 && !desk.jianpu
            Layout.fillWidth:true; wrapMode:Text.Wrap; color:"#475d53"
            text: desk.rows[desk.part]?.status || qsTranslate("Piano","按共同节拍出谱，非 DuET。")
        }
        RowLayout {
            visible: desk.pages.length>0
            Label { text: desk.scoreTitle + (desk.s.duetFull ? qsTranslate("Piano","   /   全曲") : qsTranslate("Piano","   /   局部")); color: "#475d53"; Layout.fillWidth: true }
            StudioButton { objectName: "scoreZoomOut"; text: "−"; tip: qsTranslate("Piano","缩小谱面"); enabled: desk.pages.length && desk.zoom>.55; onClicked: desk.zoom-=.15 }
            Label { text: Math.round(desk.zoom*100)+"%"; font.family: "Consolas"; color: "#475d53" }
            StudioButton { objectName: "scoreZoomIn"; text: "+"; tip: qsTranslate("Piano","放大谱面"); enabled: desk.pages.length && desk.zoom<2.4; onClicked: desk.zoom+=.15 }
        }
    }
    WorkspaceDialog {
        id: exports; objectName: "scoreExports"; lightTheme: true; anchors.centerIn: parent; modal: true; title: qsTranslate("Piano","导出乐谱"); standardButtons: Dialog.Cancel
        property string bound: ""
        readonly property var midiParts: desk.s.duetMidiParts
        readonly property bool midiAvailable: (outputPart.currentIndex === 0)
            ? desk.aligned.every(row=>midiParts.includes(row.key))
            : midiParts.includes(desk.available[outputPart.currentIndex-1]?.key)
        width: Math.min(390, desk.width - 48)
        contentItem: ColumnLayout {
            spacing: 8
            Label {
                text: desk.scoreTitle + " · " + (desk.s.duetFull ? qsTranslate("Piano","全曲") : qsTranslate("Piano","局部"))
                elide: Text.ElideRight; Layout.fillWidth: true
            }
            Label { text: qsTranslate("Piano","谱件") }
            ComboBox { id: outputPart; onActivated: outputFormat.currentIndex=0; model: [qsTranslate("Piano","全部对齐谱件")].concat(desk.available.map(r=>r.label)); Layout.fillWidth: true }
            Label { text: qsTranslate("Piano","格式") }
            Label { visible: !exports.midiAvailable; text: "MusicXML" }
            ComboBox { id: outputFormat; visible: exports.midiAvailable; model: exports.midiAvailable ? [qsTranslate("Piano","MusicXML 和 MIDI"),"MusicXML","MIDI"] : ["MusicXML"]; Layout.fillWidth: true }
            StudioButton {
                text: qsTranslate("Piano","确认导出"); marked: true
                objectName: "scoreConfirmExport"
                enabled: !!desk.available.length && !desk.s.busy && exports.bound===desk.candidateId
                onClicked: {
                    const key=desk.available[outputPart.currentIndex-1]?.key
                    const fmt=exports.midiAvailable ? ["",".musicxml",".mid"][outputFormat.currentIndex] : ".musicxml"
                    workspace.refreshScore()
                    exports.close()
                    if (desk.available.length && (outputPart.currentIndex===0 || key && desk.available.some(row=>row.key===key)))
                        workspace.exportDuet(key || "",fmt)
                }
            }
        }
    }
}
