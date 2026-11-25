import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Native

WorkspaceDialog {
    id: editor
    lightTheme: true
    objectName: "stemEditor"
    property bool showTiming: false
    anchors.centerIn: Overlay.overlay
    modal: true
    width: Math.min(670,(Overlay.overlay?.width || parent.width)-24)
    height: Math.min(480,(Overlay.overlay?.height || parent.height)-24)
    title: qsTranslate("Piano","分轨设置")
    standardButtons: Dialog.Close
    property var s: workspace.state
    property string candidateId: ""
    property int stage: 0
    property bool awaiting: false
    property int revision: 0
    readonly property bool configured: { revision; return tracks.length>0 && tracks.every(t=>t.path && t.label.trim() && t.program>=0) }
    property bool showAdvanced: false
    readonly property var current: s.mixes.find(r=>r.id===candidateId)
    readonly property bool activeCandidate: !!current && !s.dirty
    readonly property string candidateName: current?.label || ""
    readonly property bool knownGrid: !!candidateId && s.duet.candidate===candidateId && s.duet.schema==="candidate-stems-v1" && !s.duet.timing_pending
    readonly property bool hasGrid: knownGrid || !!grid
    property var tracks: []
    property var recovered: []
    property string grid: ""
    property bool aligned: false
    property bool checked: false
    property string fileRow: ""
    property int pick: 0
    signal advanced()
    signal saveRequested(string target, string candidate)
    readonly property var programs: [
        {v:-2,label:qsTranslate("Piano","选择乐器")},
        {v:0,label:qsTranslate("Piano","钢琴")},{v:24,label:qsTranslate("Piano","原声吉他")},
        {v:40,label:qsTranslate("Piano","小提琴")},{v:41,label:qsTranslate("Piano","中提琴")},
        {v:42,label:qsTranslate("Piano","大提琴")},{v:43,label:qsTranslate("Piano","低音提琴")},
        {v:56,label:qsTranslate("Piano","小号")},{v:71,label:qsTranslate("Piano","单簧管")},
        {v:73,label:qsTranslate("Piano","长笛")},{v:68,label:qsTranslate("Piano","双簧管")},
        {v:-1,label:qsTranslate("Piano","其他（GM 编号）")}]
    function start(id, chooseScoreTracks=false) {
        candidateId=id; grid=""; stage=0; recovered=[]; showAdvanced=showTiming; invalidate()
        const old = s.duet.candidate === id ? s.duet : null
        if (old?.schema === "candidate-stems-v1")
            tracks=Object.values(old.tracks).map(t=>({id:t.id,label:t.label,kind:t.kind==="combined"?"combined":"isolated",program:t.program ?? 0,path:t.path||"",midi:t.midi||""}))
        else if (old)
            tracks=[{id:workspace.newStemId(),label:qsTranslate("Piano","钢琴"),program:0,kind:"isolated",path:old.tracks.piano.path,midi:""},
                    {id:workspace.newStemId(),label:qsTranslate("Piano","小提琴"),program:40,kind:"isolated",path:old.tracks.violin.path,midi:""}]
        else tracks=[]
        if (chooseScoreTracks && tracks.length) stage=1
        open()
    }
    function openRecovered(candidate, entries) {
        start(candidate)
        recovered=entries
        const keyboard=entries.filter(t=>t.role==="Keyboard")
        tracks=keyboard.length===1 ? [Object.assign({},keyboard[0],{program:0})] : entries
        stage=1
        invalidate()
    }
    function addTrack() {
        tracks=tracks.concat([{id:workspace.newStemId(),label:"",program:-2,kind:"isolated",path:"",midi:""}])
        invalidate()
    }
    function update(id,key,value, recheckAlignment) {
        const row=tracks.find(r=>r.id===id)
        if(!row) return
        row[key]=value
        const next = tracks.slice()
        if (key !== "label") tracks = next
        invalidate()
    }
    function removeTrack(id) { tracks=tracks.filter(r=>r.id!==id); invalidate() }
    function invalidate() { revision++; checked=false; aligned=false; awaiting=false }
    function acceptWavs(urls) {
        if (!activeCandidate || !visible) return
        const next=tracks.slice()
        for (let url of urls) {
            const path=url.toString()
            if (next.length>=15 || next.some(t=>t.path===path)) continue
            next.push({id:workspace.newStemId(),label:basename(path).replace(/\.(wav|wave)$/i,""),
                program:-2,kind:"isolated",path:path,midi:""})
        }
        tracks=next
        invalidate()
    }
    function request() { return JSON.stringify({tracks:tracks,grid:grid,aligned:aligned,proof:s.stemProof || "",allow_pending:true}) }
    function clock(seconds) {
        const t=Math.max(0,Math.floor(seconds||0))
        return Math.floor(t/60)+":"+String(t%60).padStart(2,"0")
    }
    function basename(path) {
        const name=(path||"").split(/[\\/]/).pop()
        try { return decodeURIComponent(name) } catch(_) { return name }
    }

    Native.FileDialog {
        id: addFiles; objectName: "stemAddFiles"
        title: qsTranslate("Piano","选择分轨 WAV")
        fileMode: Native.FileDialog.OpenFiles; nameFilters: ["WAV (*.wav *.wave)"]
        onAccepted: editor.acceptWavs(selectedFiles)
    }
    Native.FileDialog {
        id: audioFile
        objectName: "stemWavFile"
        title: qsTranslate("Piano","选择分轨 WAV")
        nameFilters: ["WAV (*.wav *.wave)"]
        onAccepted: {editor.update(editor.fileRow,"path",selectedFile.toString(),true); editor.tracks=editor.tracks.slice()}
    }
    Native.FileDialog {
        id: midiFile
        objectName: "stemMidiFile"
        title: qsTranslate("Piano","选择对应 MIDI")
        nameFilters: ["MIDI (*.mid *.midi)"]
        onAccepted: {editor.update(editor.fileRow,"midi",selectedFile.toString(),true); editor.tracks=editor.tracks.slice()}
    }
    Native.FileDialog {
        id: gridFile
        objectName: "stemGridFile"
        title: qsTranslate("Piano","选择候选拍点文件")
        nameFilters: ["JSON (*.json)"]
        onAccepted: {if (editor.activeCandidate && editor.visible) { editor.grid=selectedFile.toString(); editor.invalidate() }}
    }
    Native.FileDialog {
        id: saveFile
        objectName: "stemSaveFile"
        title: qsTranslate("Piano","保存分轨副本")
        fileMode: Native.FileDialog.SaveFile; defaultSuffix: "piano"; nameFilters: ["Piano (*.piano)"]
        onAccepted: {if (editor.stage===2 && editor.activeCandidate && editor.aligned && editor.s.stemProof) {
            editor.saveRequested(selectedFile.toString(),editor.candidateId)
            workspace.saveStems(editor.candidateId,editor.request(),selectedFile.toString())
        }}
    }
    Connections {
        target: workspace
        function onProjectOpened() { editor.awaiting=false; if(editor.visible) editor.close() }
        function onChanged() {
            if (!editor.awaiting || workspace.state.busy) return
            editor.awaiting=false
            if (editor.visible && editor.activeCandidate && (workspace.state.stemHasGrid ? workspace.state.stemReady>0 : workspace.state.stemUsable>0) && workspace.state.stemProof)
                editor.stage=2
        }
    }
    onClosed: { if (s.trackPlaying === "stem-preview" || s.trackPlaying === candidateId) workspace.stop() }

    contentItem: ColumnLayout {
        spacing: 9
        Label {
            objectName: "stemCandidate"
            Layout.fillWidth: true; font.bold: true; elide: Text.ElideMiddle
            textFormat: Text.PlainText
            text: qsTranslate("Piano","候选：%1").arg(editor.candidateName)
        }
        Label {
            Layout.fillWidth: true; font.bold: true
            text: [qsTranslate("Piano","1 / 3 · 确认当前候选"),qsTranslate("Piano","2 / 3 · 核对乐器"),qsTranslate("Piano","3 / 3 · 确认并保存")][editor.stage]
        }
        ScrollView {
            id: steps
            Layout.fillHeight: true; Layout.fillWidth: true; clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: steps.availableWidth
                spacing: 8
                Label {
                    visible: editor.stage===0 && editor.tracks.length===0
                    text: qsTranslate("Piano","这版还没有独立分轨。当前候选是混音，不用重新选择或上传。")
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                Button {
                    objectName: "stemCurrentCandidatePlay"
                    visible: editor.stage===0; enabled: editor.activeCandidate && !editor.s.busy
                    text: qsTranslate("Piano","试听候选")
                    onClicked: workspace.listenMix(editor.candidateId,"mix",0,Math.min(15,editor.current.duration))
                }
                Button {
                    objectName: "stemImportLocal"
                    visible: editor.stage===0 && editor.tracks.length===0
                    text: qsTranslate("Piano","导入已有独立分轨…")
                    enabled: editor.activeCandidate && !editor.s.busy
                    onClicked: addFiles.open()
                }
                Label {
                    visible: editor.stage===0 && editor.tracks.length>0
                    text: qsTranslate("Piano","继续使用下列已关联分轨。")
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                Label {
                    visible: editor.stage===1
                    text: editor.hasGrid ? qsTranslate("Piano","沿用候选已核对节拍") : qsTranslate("Piano","可以先保存分轨并试听。出谱前再确认节拍。")
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                Button {
                    objectName: "stemNeededGrid"
                    visible: editor.stage===1 && editor.showAdvanced && !!editor.grid
                    text: editor.grid ? editor.basename(editor.grid) : qsTranslate("Piano","选择拍点文件")
                    enabled: !editor.s.busy; onClicked: gridFile.open()
                }
                Button {
                    objectName: "stemListenRecoveredStrings"
                    readonly property var stringsTrack: editor.recovered.find(t=>t.role==="Strings")
                    visible: editor.stage===1 && !!stringsTrack && !editor.tracks.some(t=>t.id===stringsTrack.id)
                    text: qsTranslate("Piano","试听弦乐")
                    onClicked: workspace.listenReviewedStem(stringsTrack.path,stringsTrack.id)
                }
                Button {
                    objectName: "stemMoreRecovered"
                    visible: editor.stage===1 && editor.showAdvanced && editor.recovered.some(t=>!editor.tracks.some(x=>x.id===t.id))
                    text: qsTranslate("Piano","显示其他已下载分轨")
                    onClicked: {
                        editor.tracks=editor.tracks.concat(editor.recovered.filter(t=>!editor.tracks.some(x=>x.id===t.id)))
                        editor.invalidate()
                    }
                }
                Button {
                    objectName: "stemAddRecovered"
                    visible: editor.stage===1 && editor.recovered.some(t=>t.role==="Strings"&&!editor.tracks.some(x=>x.id===t.id))
                    text: qsTranslate("Piano","添加弦乐轨")
                    onClicked: {
                        editor.tracks=editor.tracks.concat(editor.recovered.filter(t=>t.role==="Strings"&&!editor.tracks.some(x=>x.id===t.id)))
                        editor.invalidate()
                    }
                }
                Repeater {
                    model: editor.tracks
                    ColumnLayout {
                        id: line
                        required property var modelData
                        readonly property var track: modelData
                        property string path: modelData.path
                        property string midi: modelData.midi
                        Layout.fillWidth: true; spacing: 4
                        RowLayout {
                            Layout.fillWidth: true
                            Label {
                                Layout.fillWidth: true; elide: Text.ElideMiddle; font.bold: true; textFormat: Text.PlainText
                                text: line.path ? (line.track.label || editor.basename(line.path)) : qsTranslate("Piano","选择 WAV")
                            }
                            Button {
                                visible: editor.stage===0; text: qsTranslate("Piano","更换…"); enabled: !editor.s.busy
                                onClicked: {editor.fileRow=line.track.id; audioFile.open()}
                            }
                            ToolButton {
                                visible: editor.stage===0; text: "×"; Accessible.name: qsTranslate("Piano","移除分轨")
                                enabled: !editor.s.busy; onClicked: editor.removeTrack(line.track.id)
                            }
                            Button {
                                objectName: "stemListen-"+line.track.id
                                visible: !!line.path; enabled: !!line.path && !editor.s.busy
                                text: editor.s.trackPlaying==="stem-preview" && editor.s.stemPreview?.track===line.track.id ? qsTranslate("Piano","停止试听") : qsTranslate("Piano","试听")
                                onClicked: workspace.listenReviewedStem(line.path,line.track.id)
                            }
                        }
                        Label {
                            objectName: "stemAuditionStatus-"+line.track.id
                            visible: !!line.path && editor.s.stemPreview?.track===line.track.id
                            Layout.fillWidth: true; wrapMode: Text.Wrap
                            text: editor.s.stemPreview?.status==="quiet" ? qsTranslate("Piano","这条分轨几乎无声。")
                                : editor.s.stemPreview?.status==="unavailable" ? qsTranslate("Piano","试听未能启动。")
                                : editor.s.stemPreview?.status==="range" ?
                                    (editor.s.trackPlaying==="stem-preview" ? qsTranslate("Piano","正在试听 %1–%2") : qsTranslate("Piano","试听范围 %1–%2")).arg(editor.clock(editor.s.stemPreview.start)).arg(editor.clock(editor.s.stemPreview.end))
                                : ""
                        }
                        RowLayout {
                            visible: editor.stage===1; Layout.fillWidth: true
                            CheckBox {
                                objectName: "stemUseForScore-"+line.track.id
                                text: qsTranslate("Piano","用于出谱")
                                checked: line.track.kind==="isolated"; enabled: !editor.s.busy && !!line.path
                                onToggled: editor.update(line.track.id,"kind",checked?"isolated":"combined",true)
                            }
                            ComboBox {
                                id: instrument; objectName: "stemInstrument-"+line.track.id
                                model: editor.programs; textRole: "label"; enabled: !editor.s.busy
                                currentIndex: { const found = editor.programs.findIndex(p=>p.v===line.track.program); return found < 0 ? model.length-1 : found }
                                onActivated: (idx) => editor.update(line.track.id,"program",editor.programs[idx].v,true)
                            }
                            SpinBox {
                                visible: instrument.currentIndex === instrument.count-1; from: 0; to:127; value:Math.max(0,line.track.program)
                                editable:true; enabled: !editor.s.busy
                                onValueModified: editor.update(line.track.id,"program",value,true)
                            }
                            Label {
                                visible: line.track.kind !== "combined" && line.track.program>=0 && ![0,40].includes(line.track.program) && !line.midi
                                text: qsTranslate("Piano","此乐器需要对应的 MIDI")
                                wrapMode: Text.Wrap; Layout.fillWidth: true
                            }
                        }
                        Flow {
                            visible: editor.stage===1; Layout.fillWidth: true; spacing: 6
                            Button {
                                visible: editor.showAdvanced || !!line.midi || (line.track.kind !== "combined" && line.track.program>=0 && ![0,40].includes(line.track.program))
                                text: line.midi ? editor.basename(line.midi) : "MIDI…"; enabled: !editor.s.busy
                                onClicked: {editor.fileRow=line.track.id; midiFile.open()}
                            }
                            ToolButton {
                                text: qsTranslate("Piano","清除 MIDI"); visible: editor.showAdvanced && !!line.midi; enabled: !editor.s.busy
                                onClicked: {editor.update(line.track.id,"midi","",true); editor.tracks=editor.tracks.slice()}
                            }
                        }
                        RowLayout {
                            visible: editor.stage===1 && editor.showAdvanced; Layout.fillWidth: true
                            TextField {
                                objectName: "stemName-"+line.track.id; Layout.fillWidth: true; placeholderText: qsTranslate("Piano","分轨名")
                                text: line.track.label; enabled: !editor.s.busy
                                onTextEdited: editor.update(line.track.id,"label",text,true)
                            }

                        }
                        Label {
                            visible: editor.checked && !!editor.s.stemCheck[line.track.id]
                            text: editor.s.stemCheck[line.track.id] || ""; wrapMode: Text.Wrap; Layout.fillWidth: true
                        }
                        Rectangle { color: "#d6ddd3"; Layout.fillWidth: true; implicitHeight: 1 }
                    }
                }
                Button {
                    objectName: "stemAddWavs"
                    visible: editor.stage===0 && editor.tracks.length>0
                    text: qsTranslate("Piano","再添加 WAV…")
                    enabled: editor.tracks.length<15 && !editor.s.busy
                    onClicked: addFiles.open()
                }
                Button {
                    visible: editor.stage===1
                    text: qsTranslate("Piano","高级选项") + (editor.showAdvanced ? "  −" : "  +")
                    enabled: !editor.s.busy; onClicked: editor.showAdvanced=!editor.showAdvanced
                }
                Flow {
                    Layout.fillWidth: true; spacing: 6
                    visible: editor.stage===1 && editor.showAdvanced
                    Button {
                        visible: !editor.grid; text: qsTranslate("Piano","导入拍点文件…")
                        enabled: !editor.s.busy; onClicked: gridFile.open()
                    }
                    Button {
                        visible: !!editor.grid
                        text: qsTranslate("Piano","清除已选拍点文件"); enabled: !editor.s.busy
                        onClicked: {editor.grid=""; editor.invalidate()}
                    }
                    Button {
                        text: qsTranslate("Piano","高级：导入现有配置"); enabled: !editor.s.busy
                        onClicked: {editor.close(); editor.advanced()}
                    }
                }
            }
        }
        Label {
            visible: editor.checked && !!editor.s.stemSetupError
            text: editor.s.stemSetupError || ""; color: "#813c2d"; wrapMode: Text.Wrap; Layout.fillWidth: true
        }
        Label {
            visible: editor.stage===2
            text: (editor.s.stemHasGrid ? qsTranslate("Piano","%1 / %2 条可出谱。长度一致不代表已对齐，请试听核对。") : qsTranslate("Piano","%1 / %2 条音频可试听。长度一致不代表已对齐，请试听核对。")).arg(editor.s.stemHasGrid ? editor.s.stemReady : editor.s.stemUsable).arg(editor.tracks.length)
            Layout.fillWidth: true; wrapMode: Text.Wrap
        }
        Button {
            objectName: "stemCompareCandidate"
            visible: editor.stage===2; enabled: editor.activeCandidate && !editor.s.busy
            text: qsTranslate("Piano","试听候选")
            onClicked: workspace.listenMix(editor.candidateId,"mix",0,Math.min(15,editor.current.duration))
        }
        CheckBox {
            objectName: "stemAlignment"
            visible: editor.stage===2; Layout.fillWidth: true
            text: qsTranslate("Piano","我已确认分轨与此候选同起点")
            checked: editor.aligned; enabled: !editor.s.busy
            onToggled: editor.aligned=checked
        }
        RowLayout {
            Layout.fillWidth: true
            Button {
                objectName: "stemBack"; visible: editor.stage>0
                text: qsTranslate("Piano","上一步"); enabled: !editor.s.busy
                onClicked: { editor.stage--; editor.invalidate() }
            }
            Item { Layout.fillWidth: true }
            StudioButton {
                objectName: "stemPrimary"; marked: true; visible: editor.stage!==0 || editor.tracks.length>0
                text: editor.stage===0 ? qsTranslate("Piano","核对乐器") :
                    editor.stage===1 ? qsTranslate("Piano","检查并继续") : qsTranslate("Piano","保存分轨副本")
                enabled: editor.activeCandidate && !editor.s.busy && (editor.stage===0 && editor.tracks.length>0 ||
                    editor.stage===1 && editor.configured && (!editor.hasGrid || editor.tracks.some(t=>t.kind==="isolated")) ||
                    editor.stage===2 && editor.aligned && !!editor.s.stemProof && (editor.s.stemHasGrid ? editor.s.stemReady>0 : editor.s.stemUsable>0))
                onClicked: {
                    if (editor.stage===0) editor.stage=1
                    else if (editor.stage===1) {
                        editor.checked=true; editor.awaiting=true
                        workspace.validateStems(editor.candidateId,editor.request())
                    } else saveFile.open()
                }
            }
        }
    }
}
