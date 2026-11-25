import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Window

ApplicationWindow {
    id: win
    width: Math.min(1440, Screen.desktopAvailableWidth - 60)
    height: Math.min(900, Screen.desktopAvailableHeight - 70)
    minimumWidth: 1000
    minimumHeight: 620
    visible: true
    title: "Piano 钢琴工作区 · " + s.title + " — Qt P8"
    color: "#12171f"
    property var s: workspace.state
    property color mint: "#78ddc0"
    property color muted: "#97a3b4"
    property string page: "项目素材与转录"
    property var externalQueue: []
    function nextExternal() {
        if (!s.busy && !discardOpen.visible && !openDialog.visible && externalQueue.length)
            requestResult(externalQueue.shift())
    }
    property string pendingOpen: ""
    property bool allowClose: false
    property string selectedSnapshot: ""
    palette.text: "#e8edf4"
    palette.windowText: "#e8edf4"
    palette.buttonText: "#e8edf4"
    palette.base: "#1a222e"
    palette.button: "#242e3b"
    palette.highlight: mint
    font.pixelSize: 15

    component Action: Button {
        id: action
        property bool accent: false
        property bool active: false
        property bool quiet: false
        implicitHeight: 36
        implicitWidth: Math.max(38, label.implicitWidth + 24)
        hoverEnabled: true
        contentItem: Text {
            id: label
            text: action.text
            color: !action.enabled ? "#647080" : action.accent ? "#102d27" : "#e8edf4"
            font.pixelSize: 14
            horizontalAlignment: action.quiet ? Text.AlignLeft : Text.AlignHCenter
            leftPadding: action.quiet ? 10 : 0
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 7
            color: !action.enabled ? "#252e39" : action.down ? (action.accent ? "#69c8af" : "#36534f") : action.accent ? (action.hovered ? "#a2ecd8" : win.mint) :
                   action.active ? "#294d49" : action.hovered ? "#344352" : action.quiet ? "transparent" : "#242e3b"
            border.color: action.activeFocus ? win.mint : action.active ? "#5cae9c" : action.quiet ? "transparent" : "#354252"
            border.width: action.activeFocus ? 2 : 1
            Behavior on color { ColorAnimation { duration: win.s.reducedMotion ? 0 : 110 } }
        }
    }
    component Nav: Action {
        property string destination: text
        objectName: "nav-" + destination
        quiet: true; Layout.fillWidth: true; implicitHeight: win.height < 700 ? 26 : 32
        active: win.page === destination
        Accessible.selected: active
        onClicked: win.page = destination
    }
    component Heading: Text {
        color: "#ecf0f6"
        font.pixelSize: 17
        font.weight: Font.DemiBold
    }
    component Hint: Text {
        color: win.muted
        font.pixelSize: 13
        wrapMode: Text.WordWrap
    }
    component Field: TextField {
        selectByMouse: true
        color: "#eef4fa"
        font.pixelSize: 15
        implicitHeight: 35
        background: Rectangle {
            color: "#161e28"; radius: 6
            border.color: parent.activeFocus ? win.mint : "#465365"
        }
    }
    component Section: ColumnLayout {
        id: section
        property string caption
        property bool expanded: false
        property bool navigation: false
        default property alias entries: content.data
        spacing: navigation ? 1 : 5
        Layout.fillWidth: true
        Action {
            quiet: true
            implicitHeight: section.navigation ? 29 : 36
            text: (section.expanded ? "⌄  " : "›  ") + section.caption
            Layout.fillWidth: true
            onClicked: section.expanded = !section.expanded
        }
        Item {
            Layout.fillWidth: true
            implicitHeight: section.expanded ? content.implicitHeight : 0
            clip: true
            Behavior on implicitHeight { NumberAnimation { duration: win.s.reducedMotion ? 0 : 140; easing.type: Easing.OutCubic } }
            ColumnLayout { id: content; x: 10; width: parent.width-10; spacing: section.navigation ? 2 : 5; enabled: section.expanded; visible: section.expanded || parent.implicitHeight>1 }
        }
    }
    function requestResult(path) {
        pendingOpen = path
        if (s.dirty) { discardOpen.open(); return }
        workspace.openProject(path)
    }
    function requestOpen() {
        pendingOpen = ""
        if (s.dirty) { discardOpen.open(); return }
        openDialog.open()
    }
    onActiveChanged: if (!active) workspace.cancelGesture()
    onPageChanged: { workspace.cancelGesture(); workspace.materialsStop() }
    onClosing: function(event) {
        workspace.cancelGesture()
        if (s.busy) { event.accepted = false; busyCloseDialog.open(); return }
        if (s.dirty && !allowClose) { event.accepted = false; closeDialog.open() }
    }
    Shortcut { sequence: "Ctrl+O"; enabled: !s.busy; onActivated: requestOpen() }
    Shortcut { sequence: "Ctrl+Shift+S"; enabled: s.loaded && !s.busy; onActivated: saveDialog.open() }
    Shortcut { sequence: "Ctrl+S"; enabled: s.loaded && !s.busy; onActivated: saveDialog.open() }
    Shortcut { sequence: "Ctrl+Z"; enabled: s.canUndo && !s.busy; onActivated: workspace.undo() }
    Shortcut { sequence: "Ctrl+Y"; enabled: s.canRedo && !s.busy; onActivated: workspace.redo() }
    Shortcut { sequence: "Escape"; enabled: !s.busy; onActivated: workspace.escape() }
    FileDialog {
        onVisibleChanged: if (!visible) Qt.callLater(win.nextExternal)
        id: openDialog; title: "打开项目（原工程只读）"; nameFilters: ["Piano 项目 (*.piano)"]
        onAccepted: { win.page = "编辑与核对"; workspace.openProject(selectedFile.toString()) }
    }
    FileDialog {
        id: coverXml; title: "导出当前谱面草稿"; fileMode: FileDialog.SaveFile
        defaultSuffix: "musicxml"; nameFilters: ["MusicXML (*.musicxml)"]
        onAccepted: workspace.exportDraftXml(selectedFile.toString())
    }
    FileDialog {
        id: coverMidi; title: "导出当前演奏 MIDI"; fileMode: FileDialog.SaveFile
        defaultSuffix: "mid"; nameFilters: ["MIDI (*.mid)"]
        onAccepted: workspace.exportMidi(selectedFile.toString())
    }
    Dialog {
        id: coverPages; title: "谱面草稿"; anchors.centerIn: parent
        width: win.width * .80; height: win.height * .88; modal: true
        standardButtons: Dialog.Close
        contentItem: ListView {
            clip: true; model: s.scoreCurrent ? s.scorePages : []
            delegate: Image {
                required property var modelData
                width: ListView.view.width; fillMode: Image.PreserveAspectFit
                height: sourceSize.width ? width * sourceSize.height / sourceSize.width : 0
                source: modelData
            }
        }
    }
    FileDialog {
        id: saveDialog; title: "另存为新项目（不覆盖已有文件）"; fileMode: FileDialog.SaveFile
        defaultSuffix: "piano"; nameFilters: ["Piano 项目 (*.piano)"]
        onAccepted: workspace.saveAs(selectedFile.toString())
    }
    Dialog {
        id: busyCloseDialog; objectName: "busyCloseDialog"
        palette.window: "#202b37"
        background: Rectangle { color: "#202b37"; radius: 10; border.color: "#456052" }
        anchors.centerIn: parent; title: "任务尚未结束"; modal: true
        width: Math.min(440, win.width - 60)
        standardButtons: Dialog.Ok
        contentItem: Label {
            text: workspace.materialsController.state.running
                ? "转录仍在进行。请返回录音与转录页取消，或等待保存完成后关闭。"
                : "正在处理当前任务。请等待完成后再关闭，当前草稿会保留。"
            wrapMode: Text.Wrap
        }
        onAccepted: if (workspace.materialsController.state.running) win.page = "项目素材与转录"
    }
    Dialog {
        onClosed: Qt.callLater(win.nextExternal)
        id: discardOpen; anchors.centerIn: parent; title: "草稿尚未另存"; modal: true
        palette.window: "#202b37"
        background: Rectangle { color: "#202b37"; radius: 10; border.color: "#456052" }
        standardButtons: Dialog.Discard | Dialog.Cancel
        Label { text: "放弃当前草稿并打开其他项目？原工程不受影响。" }
        onDiscarded: { if (win.pendingOpen) workspace.openProject(win.pendingOpen); else openDialog.open() }
    }
    Dialog {
        id: closeDialog; anchors.centerIn: parent; title: "草稿尚未另存"; modal: true
        palette.window: "#202b37"
        background: Rectangle { color: "#202b37"; radius: 10; border.color: "#456052" }
        standardButtons: Dialog.Discard | Dialog.Cancel
        Label { text: "关闭将丢弃本次草稿。按取消可返回并另存。" }
        onDiscarded: { win.allowClose = true; win.close() }
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 68; color: "#202731"
            RowLayout {
                anchors.fill: parent; anchors.margins: 14; spacing: 12
                Heading { text: "piano"; font.pixelSize: 25; color: win.mint }
                ColumnLayout {
                    Layout.preferredWidth: win.width > 1200 ? 180 : 115; spacing: 3
                    Text { text: s.title; color: "#eef4fa"; font.pixelSize: 15; elide: Text.ElideMiddle; Layout.fillWidth: true }
                    Hint { text: !s.loaded ? "编辑工作区" : s.dirty ? "● 草稿未另存" : s.saved ? "✓ 已另存" : "原工程 · 只读"; color: s.dirty ? "#f0bf72" : win.muted }
                }
                Action { text: "打开"; enabled: !s.busy; onClicked: requestOpen(); ToolTip.visible: hovered; ToolTip.text: "Ctrl+O" }
                Action { text: "↶"; enabled: s.canUndo && !s.busy; onClicked: workspace.undo(); ToolTip.visible: hovered; ToolTip.text: "撤销 Ctrl+Z"; Accessible.name: "撤销" }
                Action { text: "↷"; enabled: s.canRedo && !s.busy; onClicked: workspace.redo(); ToolTip.visible: hovered; ToolTip.text: "重做 Ctrl+Y"; Accessible.name: "重做" }
                Item { Layout.fillWidth: true }
                Action {
                    objectName: "transportPlay"
                    text: s.playing ? "■ 停止" : "▶ 播放"; accent: true
                    enabled: s.loaded && !s.busy && (s.playing || (studio.notation ? s.scoreCurrent :
                             s.source === "midi" ? s.count > 0 : s.audioReady))
                    onClicked: {
                        if (s.playing) workspace.stop()
                        else if (studio.notation) workspace.auditionScore()
                        else workspace.play()
                    }
                }
                Text { text: (workspace.position).toFixed(3) + " s"; color: "#eff7fa"; font.pixelSize: 18; font.family: "Consolas"; Layout.preferredWidth: 100 }
                Action { text: "另存项目"; enabled: s.loaded && !s.busy; onClicked: saveDialog.open(); ToolTip.visible: hovered; ToolTip.text: "Ctrl+Shift+S · 不覆盖原工程" }
            }
        }
        Hint {
            visible: !!s.coverExcerpt.candidate_id
            Layout.leftMargin: 16
            text: visible ? s.coverExcerpt.label + "   " + s.coverExcerpt.start.toFixed(2) + "–" + s.coverExcerpt.end.toFixed(2) + " 秒   ·   " + s.coverExcerpt.review : ""
        }
        RowLayout {
            visible: !!s.keyboardDraft.candidate_id
            enabled: !s.busy && !s.interacting
            Layout.leftMargin: 16
            Hint { text: "起点（秒）" }
            TextField { id: listenFrom; placeholderText: s.keyboardReview.beats ? "段首" : "0"; Layout.preferredWidth: 64; Accessible.name: "对听起点" }
            Action { text: "从选中音"; enabled: !!s.selected.id; onClicked: listenFrom.text = s.selected.start.toFixed(3) }
            Action { text: s.keyboardReview.beats ? "听合奏＋节拍" : "听 Cover"; onClicked: workspace.listenKeyboard(false, Number(listenFrom.text)) }
            Action { text: "听谱面"; enabled: s.scoreCurrent; onClicked: workspace.listenKeyboard(true, Number(listenFrom.text)) }
            Action { text: "停止"; onClicked: workspace.stop() }
            Action { text: "更新谱面"; enabled: !s.keyboardReview.beats || s.keyboardReview.bars.length > 0; onClicked: workspace.generateFullDraft() }
            Action { text: "看谱"; enabled: s.scoreCurrent; onClicked: coverPages.open() }
            Action { text: "导出 MusicXML"; enabled: s.scoreCurrent; onClicked: coverXml.open() }
            Action { text: "导出 MIDI"; onClicked: coverMidi.open() }
        }
        KeyboardMeter {
            visible: !!s.keyboardDraft.candidate_id
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            enabled: !s.busy && !s.interacting
            doc: s.keyboardReview
            matched: s.keyboardHasB
        }
        Hint {
            visible: !!s.keyboardDraft.candidate_id
            Layout.leftMargin: 16
            text: visible ? s.keyboardDraft.label + " · " + (s.keyboardReview.beats ? s.keyboardReview.origin_label + " · 第一拍、重音及段外待确认" : s.keyboardDraft.grid_source) + (s.scoreStale ? " · 旧谱已过期，请更新谱面" : " · 手别与时值待试奏") : ""
        }
        RowLayout {
            visible: s.coverMelody
            enabled: !s.busy && !s.interacting
            Layout.leftMargin: 16
            Action { text: "听同段 Cover"; onClicked: { workspace.stop(); workspace.setSource("recording"); workspace.play() } }
            Action { objectName: "coverNotation"; text: "生成片段谱"; onClicked: workspace.generateFullDraft() }
            Action { text: "查看谱面"; enabled: s.scoreCurrent; onClicked: coverPages.open() }
            Action { text: "听谱面回放"; enabled: s.scoreCurrent; onClicked: workspace.auditionScore() }
            Action { text: "导出片段 MusicXML"; enabled: s.scoreCurrent; onClicked: coverXml.open() }
            Action { text: "导出旋律 MIDI"; onClicked: coverMidi.open() }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
            Rectangle {
                Layout.preferredWidth: win.width < 1200 ? 164 : 188; Layout.fillHeight: true; color: "#181f28"
                ScrollView {
                    id: sidebar; objectName: "sidebar"
                    anchors.fill: parent; anchors.margins: 8; contentWidth: availableWidth; clip: true
                    ColumnLayout {
                        width: sidebar.availableWidth; spacing: 4
                        Section {
                            caption: "项目素材"; expanded: true; navigation: true
                            Nav { objectName: "materialsNav"; text: "录音与转录"; destination: "项目素材与转录" }
                            Nav { text: "版本历史" }
                        }
                        Section {
                            caption: "编辑与核对"; expanded: true; navigation: true
                            Nav { text: "音符编辑"; destination: "编辑与核对" }
                            Nav { text: "核对工具" }
                            Nav { text: "分析与报告" }
                        }
                        Section {
                            caption: "创作与编配"; expanded: true; navigation: true
                            Nav { text: "和声改善" }
                            Nav { text: "编配" }
                            Nav { text: "候选对比" }
                            Nav { text: "完整续写" }
                        }
                        Section {
                            caption: "成品与导出"; expanded: true; navigation: true
                            Nav { text: "成品与乐谱" }
                            Nav { text: "文件导出"; destination: "成品与导出" }
                        }
                        Nav { text: "账号与设置" }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.topMargin: 10; Layout.bottomMargin: 10; spacing: 10
                visible: win.page === "编辑与核对"
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 146; color: "#202a36"; radius: 10
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 7
                        RowLayout { Heading { text: "项目轨道" } Item { Layout.fillWidth: true }  }
                        RowLayout {
                            Action { text: "原录音"; Layout.preferredWidth: 100; active: s.source === "recording"; enabled: s.audioReady && !s.busy; onClicked: workspace.setSource("recording") }
                            Canvas {
                                id: waveform; Layout.fillWidth: true; Layout.fillHeight: true
                                onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
                                Connections { target: workspace; function onChanged() { waveform.requestPaint() } }
                                onPaint: {
                                    var c = getContext("2d"); c.reset(); c.fillStyle = "#151e29"; c.fillRect(0,0,width,height)
                                    if (!s.peaks.length) return
                                    c.strokeStyle = "#899aaa"; c.lineWidth = 1
                                    for (var i=0;i<s.peaks.length;i++) {
                                        var x = i * width/s.peaks.length, h = Math.max(1,s.peaks[i]*(height-6)/2)
                                        c.beginPath(); c.moveTo(x,height/2-h); c.lineTo(x,height/2+h); c.stroke()
                                    }
                                }
                                Hint { anchors.centerIn: parent; text: !s.loaded ? "等待打开项目" : !s.audioReady ? "波形未就绪" : "" }
                            }
                        }
                        RowLayout {
                            Action { text: "钢琴 MIDI"; Layout.preferredWidth: 100; active: s.source === "midi"; enabled: s.loaded && !s.busy; onClicked: workspace.setSource("midi") }
                            Canvas {
                                id: overview; objectName: "overview"; Layout.fillWidth: true; Layout.fillHeight: true
                                onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
                                Connections { target: workspace; function onChanged() { overview.requestPaint() } function onNotesChanged() { overview.requestPaint() } }
                                onPaint: {
                                    var c = getContext("2d"); c.reset(); c.fillStyle = "#142a2a"; c.fillRect(0,0,width,height)
                                    if (!s.loaded) return
                                    var notes = workspace.notes
                                    c.fillStyle = "#7ad7bb"
                                    for (var i=0;i<notes.length;i++) {
                                        var n=notes[i]; c.fillRect(n.start/Math.max(.1,s.duration)*width,(s.high-n.pitch)/(s.high-s.low+1)*(height-4), Math.max(2,(n.end-n.start)/Math.max(.1,s.duration)*width),2)
                                    }
                                    // Interactive view range is rendered by ViewRange below.
                                }
                                ViewRange { anchors.fill: parent; bridge: workspace; state: s }
                                Rectangle { visible: s.playing; x: workspace.position/Math.max(.1,s.duration)*parent.width; width: 2; height: parent.height; color: "#fff2ce" }
                            }
                        }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true; color: "#19212c"; radius: 10
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 10; spacing: 6
                        RowLayout {
                            Heading { text: "钢琴卷帘" }
                            Hint { text: "视图 " + s.viewStart.toFixed(2) + "–" + s.viewEnd.toFixed(2) + " s"; font.pixelSize: 12 }
                            Item { Layout.fillWidth: true }
                            Action { text: "‹"; enabled: s.loaded; onClicked: workspace.pan(-.5); Accessible.name: "向前平移" }
                            Action { text: "›"; enabled: s.loaded; onClicked: workspace.pan(.5); Accessible.name: "向后平移" }
                            Action { text: "−"; enabled: s.loaded; onClicked: workspace.zoom(1.5); Accessible.name: "缩小" }
                            Action { text: "+"; enabled: s.loaded; onClicked: workspace.zoom(.67); Accessible.name: "放大" }
                            Action { text: "全曲"; enabled: s.loaded; onClicked: workspace.zoom(10000) }
                            Action { text: "音域"; enabled: s.loaded; onClicked: workspace.pitchZoom(); ToolTip.visible: hovered; ToolTip.text: "切换全音域 / 两个八度；PageUp、PageDown 移动音域" }
                        }
                        FocusScope {
                            id: roll; objectName: "roll"; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                            property real keysWidth: 45
                            property real rowHeight: Math.max(1,(height-26)/(s.high-s.low+1))
                            property real span: Math.max(.1,s.viewEnd-s.viewStart)
                            property real laneWidth: width-keysWidth
                            Keys.onLeftPressed: workspace.adjacentNote(-1)
                            Keys.onRightPressed: workspace.adjacentNote(1)
                            Keys.onUpPressed: workspace.transpose(1)
                            Keys.onDownPressed: workspace.transpose(-1)
                            Keys.onSpacePressed: workspace.play()
                            Keys.onPressed: function(event) {
                                if (event.key === Qt.Key_PageUp) { workspace.panPitch(12); event.accepted=true }
                                if (event.key === Qt.Key_PageDown) { workspace.panPitch(-12); event.accepted=true }
                            }
                            Rectangle { anchors.fill: parent; color: "#111923"; border.color: roll.activeFocus ? win.mint : "#354454" }
                            Canvas {
                                id: grid; anchors.fill: parent
                                onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
                                Connections { target: workspace; function onChanged() { grid.requestPaint() } }
                                onPaint: {
                                    var c=getContext("2d"); c.reset(); c.font="12px 'Microsoft YaHei UI'"
                                    for(var p=s.low;p<=s.high;p++) {
                                        var y=26+(s.high-p)*roll.rowHeight
                                        var black=[1,3,6,8,10].indexOf(p%12)>=0
                                        c.fillStyle=black?"#1d2735":"#253140"; c.fillRect(roll.keysWidth,y,roll.laneWidth,roll.rowHeight-1)
                                        c.fillStyle=black?"#171f29":"#bbc7d1"; c.fillRect(0,y,roll.keysWidth-3,roll.rowHeight-1)
                                        if(p%12===0) { c.fillStyle="#15222c"; c.fillText("C"+(Math.floor(p/12)-1),5,y+Math.max(10,roll.rowHeight-2)) }
                                    }
                                    var step=Math.pow(10,Math.floor(Math.log(roll.span/5)/Math.LN10)); while(roll.span/step>8)step*=2
                                    for(var t=Math.ceil(s.viewStart/step)*step;t<=s.viewEnd;t+=step) {
                                        var x=roll.keysWidth+(t-s.viewStart)/roll.span*roll.laneWidth
                                        c.strokeStyle="#364252"; c.beginPath();c.moveTo(x,26);c.lineTo(x,height);c.stroke()
                                        c.fillStyle="#afbdcf"; c.fillText(t.toFixed(step<1?1:0)+" s",x+3,17)
                                    }
                                }
                            }

                            Repeater {
                                model: workspace.notes
                                delegate: Rectangle {
                                    id: noteRect
                                    required property var modelData
                                    property var shown: s.preview.id === modelData.id ? s.preview : modelData
                                    property bool chosen: s.selected.id === modelData.id
                                    property bool shortNote: width < 28
                                    property real trueStart: roll.keysWidth+(shown.start-s.viewStart)/roll.span*roll.laneWidth
                                    x: Math.max(roll.keysWidth,trueStart)
                                    y: 26+(s.high-shown.pitch)*roll.rowHeight+1
                                    width: Math.max(3,(Math.min(shown.end,s.viewEnd)-Math.max(shown.start,s.viewStart))/roll.span*roll.laneWidth)
                                    height: Math.max(3,roll.rowHeight-2)
                                    visible: shown.end>s.viewStart && shown.start<s.viewEnd && shown.pitch>=s.low && shown.pitch<=s.high
                                    z: chosen ? 2 : 1
                                    color: chosen ? "#efba64" : win.mint; radius: 2
                                    border.color: "#fff2ce"; border.width: chosen ? 2 : 0
                                    Rectangle {
                                        visible: modelData.locked; width: 7; height: 6; color: "#192431"; radius: 1; anchors.right: parent.right; anchors.rightMargin: 2; anchors.verticalCenter: parent.verticalCenter
                                        Rectangle { width: 5; height: 5; x: 1; y: -3; radius: 3; color: "transparent"; border.color: "#192431" }
                                    }
                                    Rectangle {
                                        visible: !modelData.locked && shown.start>=s.viewStart && ((chosen && noteRect.shortNote) || (noteInput.hoveredNote.id===modelData.id && noteInput.edge==="left"))
                                        x: noteRect.shortNote ? -13 : 0; y: (parent.height-height)/2; width: noteRect.shortNote ? 8 : 5; height: noteRect.shortNote ? 10 : parent.height
                                        color: "#fff2ce"; border.color: "#263b38"; radius: 2
                                    }
                                    Rectangle {
                                        visible: !modelData.locked && shown.end<=s.viewEnd && ((chosen && noteRect.shortNote) || (noteInput.hoveredNote.id===modelData.id && noteInput.edge==="right"))
                                        x: noteRect.shortNote ? parent.width+5 : parent.width-5; y: (parent.height-height)/2; width: noteRect.shortNote ? 8 : 5; height: noteRect.shortNote ? 10 : parent.height
                                        color: "#fff2ce"; border.color: "#263b38"; radius: 2
                                    }
                                }
                            }
                            Rectangle {
                                visible: s.playing && workspace.position>=s.viewStart && workspace.position<=s.viewEnd
                                x: roll.keysWidth+(workspace.position-s.viewStart)/roll.span*roll.laneWidth; y: 23; width: 2; height: parent.height-23; color: "#e8fff6"
                                Rectangle { width: 8; height: 8; rotation: 45; x: -3; color: "#e8fff6" }
                            }
                            NoteInput {
                                id: noteInput; objectName: "noteInput"; anchors.fill: parent; z: 10
                                bridge: workspace; state: s; editor: roll
                                onChoose: function(candidates) { notePicker.candidates=candidates; notePicker.open() }
                            }
                            ColumnLayout {
                                z: 11
                                anchors.centerIn: parent; visible: !s.loaded || s.count===0; spacing: 12
                                Heading { text: s.loaded ? "项目中没有音符" : "从一段钢琴创意开始" }
                                Hint { text: s.loaded ? "原录音仍可试听。可在素材页重新转录。" : "打开已有 .piano 项目，原始素材将保持独立。" }
                                Action { text: "打开项目"; accent: true; enabled: !s.busy; onClicked: requestOpen() }
                            }
                        }
                        RowLayout {
                            Action { id: velocityToggle; text: checked ? "⌄ 力度" : "› 力度"; checkable: true; checked: true }
                            Item { Layout.fillWidth: true }
                            Hint { text: s.count + " 个音符" }
                        }
                        Item {
                            id: velocityLane; objectName: "velocityLane"
                            Layout.fillWidth: true; Layout.preferredHeight: velocityToggle.checked ? 70 : 0; clip: true
                            Behavior on Layout.preferredHeight { NumberAnimation { duration: s.reducedMotion ? 0 : 140 } }
                            Rectangle { anchors.fill: parent; color: "#141c26" }
                            Text { text: "127\n\n0"; color: win.muted; font.pixelSize: 11; x: 5; y: 3 }
                            Repeater {
                                model: workspace.notes
                                delegate: Rectangle {
                                    required property var modelData
                                    property var shown: s.preview.id === modelData.id ? s.preview : modelData
                                    property bool chosen: s.selected.id===modelData.id
                                    x: roll.keysWidth+(shown.start-s.viewStart)/roll.span*roll.laneWidth
                                    width: chosen ? 6 : 4; height: shown.velocity/127*58; y: 65-height
                                    visible: shown.start>=s.viewStart && shown.start<s.viewEnd
                                    color: chosen ? "#efba64" : win.mint; z: chosen ? 2 : 1
                                    border.width: chosen ? 1 : 0; border.color: "#fff2ce"
                                    Rectangle { visible: chosen; x: -2; y: -3; width: 10; height: 6; color: "#fff2ce"; radius: 2 }
                                    Text { visible: chosen; text: shown.velocity; x: 8; y: -6; color: "#fff2ce"; font.pixelSize: 12 }
                                }
                            }
                            NoteInput {
                                objectName: "velocityInput"; anchors.fill: parent; z: 10
                                bridge: workspace; state: s; editor: roll; velocityMode: true
                                onChoose: function(candidates) { notePicker.candidates=candidates; notePicker.open() }
                            }
                        }
                    }
                }
            }
            Rectangle {
                visible: win.page === "编辑与核对"
                Layout.preferredWidth: win.width < 1200 ? 220 : 250; Layout.fillHeight: true; color: "#202833"
                ScrollView {
                    anchors.fill: parent; anchors.margins: 14; contentWidth: availableWidth; clip: true
                    ColumnLayout {
                        width: parent.width; spacing: 12
                        Heading { text: s.selected.id ? "音符 · " + s.selectedName : "音符属性" }
                        Hint { text: s.selected.id ? (s.locked ? "已保护 · 不可修改" : "选中 1 个音符") : "拖动音符或两端手柄编辑；选中后可精确调整。"; Layout.fillWidth: true }
                        ColumnLayout {
                            visible: !!s.selected.id; enabled: !s.busy && !s.locked; Layout.fillWidth: true; spacing: 8
                            Hint { text: "音高（MIDI 0–127）" }
                            Field { id: pitchField; objectName: "pitchField"; Layout.fillWidth: true; Accessible.name: "音高" }
                            Hint { text: "起点 / 秒" }
                            Field { id: startField; Layout.fillWidth: true; Accessible.name: "起点秒" }
                            Hint { text: "结束 / 秒" }
                            Field { id: endField; Layout.fillWidth: true; Accessible.name: "结束秒" }
                            Hint { text: "力度（1–127）" }
                            Item {
                                id: velocitySlider; objectName: "velocitySlider"; Layout.fillWidth: true; implicitHeight: 32
                                property real value: s.selected.velocity || 1
                                Rectangle { x: 8; width: parent.width-16; height: 4; y: 14; color: "#435360"; radius: 2 }
                                Rectangle { x: 8; width: (parent.width-16)*(velocitySlider.value-1)/126; height: 4; y: 14; color: win.mint; radius: 2 }
                                Rectangle { x: 2+(parent.width-16)*(velocitySlider.value-1)/126; y: 8; width: 12; height: 16; radius: 4; color: "#e3f5ef" }
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.SizeHorCursor; preventStealing: true
                                    property real base: 1
                                    property bool started: false
                                    function update(x) { workspace.updateGesture(0,Math.round(1+126*Math.max(0,Math.min(1,(x-8)/(width-16))))-base) }
                                    onPressed: function(e) { base=velocitySlider.value; started=workspace.beginGesture(s.selected.id,"velocity"); if(started) update(e.x) }
                                    onPositionChanged: function(e) { if(pressed && started && s.interacting) update(e.x) }
                                    onReleased: { if(started) workspace.commitGesture(); started=false }
                                    onCanceled: { workspace.cancelGesture(); started=false }
                                }
                            }
                            Field { id: velocityField; Layout.fillWidth: true; Accessible.name: "力度" }
                            Action { text: "应用修改"; accent: true; Layout.fillWidth: true; onClicked: workspace.editSelected(pitchField.text,startField.text,endField.text,velocityField.text) }
                        }
                        Section { caption: "保护与范围"; Hint { text: "当前原型遵守已有保护锁及范围。设置修改保留在旧界面“编辑权限与锁”。"; Layout.fillWidth: true } }
                        Section { caption: "声部与左右手"; Hint { text: "未迁移。请在旧界面确认声部与左右手，不自动推断。"; Layout.fillWidth: true } }
                        Section { caption: "节拍与拍号"; Hint { text: "此页使用秒级时间。节拍确认仍在旧界面，不假定 BPM 或拍号。"; Layout.fillWidth: true } }
                        Section { caption: "问题标记"; Hint { text: "疑点标记编辑保留在旧界面，本页尚未迁移。"; Layout.fillWidth: true } }
                    }
                }
            }
            MaterialsPage {
                visible: win.page === "项目素材与转录"; Layout.fillWidth: true; Layout.fillHeight: true
                Layout.margins: 12; controller: workspace.materialsController; busy: s.busy
                onOpenResult: function(path) { win.requestResult(path) }
            }
            StudioPage {
                id: studio
                visible: win.page !== "编辑与核对" && win.page !== "项目素材与转录"
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: win.width < 1200 ? 14 : 24
                page: win.page; session: s; bridge: workspace
                onEditRequested: win.page = "编辑与核对"
            }
        }
        Rectangle {
            visible: !!s.error; Layout.fillWidth: true; implicitHeight: errorRow.implicitHeight+18; color: "#502c2a"
            RowLayout {
                id: errorRow; anchors.fill: parent; anchors.margins: 9
                Text { text: "操作失败：" + s.error; color: "#ffe0d4"; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 14 }
                Action { text: "关闭提示"; onClicked: workspace.dismissError() }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 36; color: "#1d2530"
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14
                BusyIndicator { running: s.busy; visible: s.busy; implicitWidth: 24; implicitHeight: 24 }
                Text { text: s.busy ? s.task + " · 处理中 " + s.elapsed + " 秒" : s.message; color: s.busy ? win.mint : "#b5c0ce"; Layout.fillWidth: true; elide: Text.ElideMiddle; font.pixelSize: 13 }
                Hint { text: "本地原型 · 时间轴：秒" }
            }
        }
    }
    Popup {
        id: notePicker; objectName: "notePicker"; anchors.centerIn: parent; width: 340; height: Math.min(360,contentColumn.implicitHeight+24)
        modal: true; focus: true
        property var candidates: []
        background: Rectangle { color: "#263440"; border.color: win.mint; radius: 8 }
        contentItem: ScrollView {
            clip: true
            Column {
                id: contentColumn; width: parent.width; spacing: 6
                Heading { text: "选择重叠音符" }
                Repeater {
                    model: notePicker.candidates
                    delegate: Action {
                        required property var modelData
                        width: 310
                        text: modelData.name+" · "+modelData.start.toFixed(3)+" s · 力度 "+modelData.velocity+" · "+modelData.id
                        onClicked: { workspace.selectNote(modelData.id); notePicker.close(); roll.forceActiveFocus() }
                    }
                }
            }
        }
    }
    Connections {
        target: workspace
        function onExternalOpen(path) { win.externalQueue.push(path); win.nextExternal() }
        function onProjectOpened() {
            listenFrom.text = "0"
            const state = workspace.state
            win.page = state.trials.length || state.mixes.length ? "候选对比" : "编辑与核对"
        }
        function onChanged() {
            if (win.externalQueue.length) Qt.callLater(win.nextExternal)
            var n = workspace.state.selected
            var snapshot = JSON.stringify(n)
            if (snapshot !== win.selectedSnapshot) {
                win.selectedSnapshot = snapshot
                pitchField.text = n.pitch===undefined ? "" : String(n.pitch)
                startField.text = n.start===undefined ? "" : n.start.toFixed(4)
                endField.text = n.end===undefined ? "" : n.end.toFixed(4)
                velocityField.text = n.velocity===undefined ? "" : String(n.velocity)
            }
        }
    }
}
