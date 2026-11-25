import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Window

ApplicationWindow {
    id: win
    width: Math.min(1440, Screen.desktopAvailableWidth - 60)
    height: Math.min(900, Screen.desktopAvailableHeight - 70)
    minimumWidth: page==="乐谱台" ? 660 : 800
    minimumHeight: page==="乐谱台" ? 420 : 500
    visible: true
    title: qsTranslate("Piano","Piano 钢琴工作区 · ") + s.title + qsTranslate("Piano"," — 音乐工作台")
    color: restyledPage ? "#f7f4ed" : "#201f1d"
    property var s: workspace.state
    property color mint: correction ? "#226f5e" : "#78ddc0"
    property color muted: correction ? "#4f625b" : "#97a3b4"
    property string page: "项目库"
    property string relocation: ""
    property string scoreCandidate: ""
    property string scoreCopyTarget: ""
    property string scoreCopyCandidate: ""
    property string lastWorkspacePage: "编辑与核对"
    readonly property var workspacePages: ["项目素材与转录","编配台","编辑与核对","乐谱台"]
    readonly property var advancedPages: [
        {label:"候选对比",route:"候选对比"}, {label:"音符明细",route:"核对工具"}, {label:"音乐分析",route:"分析与报告"},
        {label:"版本历史",route:"版本历史"}, {label:"原演奏记谱",route:"成品与乐谱"},
        {label:"原演奏导出",route:"成品与导出"}]
    readonly property string activeToolName: advancedPages.find(tool => tool.route === page)?.label || ""
    readonly property bool toolsDetail: activeToolName !== ""
    readonly property bool toolsHome: page === "工具"
    function showTools() { if (!toolsHome) page = "工具" }
    readonly property bool supportedLight: toolsHome || toolsDetail || ["编配台","乐谱台","项目素材与转录","编辑与核对","账号与设置"].includes(page)
    readonly property bool correction: page === "编辑与核对"
    readonly property bool restyledPage: supportedLight && page !== "编配台"
    readonly property bool modern: toolsHome || ["项目库","编配台","乐谱台"].includes(page)
    onVisibleChanged: if (visible && page === "项目库") workspace.refreshLibrary()
    property var externalQueue: []
    function nextExternal() {
        if (s.busy || discardOpen.visible || openDialog.visible || !externalQueue.length) return
        requestResult(externalQueue.shift())
    }
    property string pendingOpen: ""
    property bool allowClose: false
    property string selectedSnapshot: ""
    palette: WorkspacePalette { lightTheme: win.supportedLight }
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
            color: win.restyledPage ? (!action.enabled ? "#5b5e58" : action.accent ? "#ffffff" : "#20352f") :
                   (!action.enabled ? "#647080" : action.accent ? "#102d27" : "#e8edf4")
            font.pixelSize: 14
            horizontalAlignment: action.quiet ? Text.AlignLeft : Text.AlignHCenter
            leftPadding: action.quiet ? 10 : 0
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: win.restyledPage ? 4 : 7
            color: win.restyledPage ? (!action.enabled ? "#ebe8df" : action.accent ? (action.hovered ? "#205e51" : "#154d43") :
                   action.active ? "#dae8de" : action.hovered || action.down ? "#e1e5dd" : action.quiet ? "transparent" : "#faf7ef") :
                   !action.enabled ? "#252e39" : action.down ? (action.accent ? "#69c8af" : "#36534f") : action.accent ? (action.hovered ? "#a2ecd8" : win.mint) :
                   action.active ? "#294d49" : action.hovered ? "#344352" : action.quiet ? "transparent" : "#242e3b"
            border.color: win.restyledPage ? (action.activeFocus ? "#226f5e" : action.accent ? "transparent" : "#c9d2c8") : action.activeFocus ? win.mint : action.active ? "#5cae9c" : action.quiet ? "transparent" : "#354252"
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
        color: win.correction ? "#1e2724" : "#ecf0f6"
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
        color: win.correction ? "#20352f" : "#eef4fa"
        font.pixelSize: 15
        implicitHeight: 35
        background: Rectangle {
            color: win.correction ? "#fffcf6" : "#161e28"; radius: 4
            border.color: parent.activeFocus ? win.mint : win.correction ? "#c1cac0" : "#465365"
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
        relocation = ""
        pendingOpen = path
        if (s.dirty) { discardOpen.open(); return }
        workspace.openProject(path)
    }
    function requestOpen(oldPath) {
        relocation = oldPath || ""
        pendingOpen = ""
        if (s.dirty) { discardOpen.open(); return }
        openDialog.open()
    }
    onActiveChanged: { if (!active) workspace.cancelGesture(); else if (page === "项目库") workspace.refreshLibrary(); else if (page === "乐谱台") workspace.refreshScore() }
    onPageChanged: {
        workspace.cancelGesture()
        if (workspacePages.includes(page)) lastWorkspacePage = page
        if (!correction) { keyboardDetails.checked = false; listenFrom.text = "" }
        if (page === "项目库") workspace.refreshLibrary()
    }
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
        id: openDialog; title: qsTranslate("Piano","打开项目（原工程只读）"); nameFilters: [qsTranslate("Piano","Piano 项目 (*.piano)")]
        onAccepted: workspace.openRelocated(selectedFile.toString(),win.relocation)
    }
    FileDialog {
        id: coverXml; title: qsTranslate("Piano","导出当前谱面草稿"); fileMode: FileDialog.SaveFile
        defaultSuffix: "musicxml"; nameFilters: ["MusicXML (*.musicxml)"]
        onAccepted: workspace.exportDraftXml(selectedFile.toString())
    }
    FileDialog {
        id: coverMidi; title: qsTranslate("Piano","导出当前演奏 MIDI"); fileMode: FileDialog.SaveFile
        defaultSuffix: "mid"; nameFilters: ["MIDI (*.mid)"]
        onAccepted: workspace.exportMidi(selectedFile.toString())
    }
    WorkspaceDialog {
        id: coverPages; title: qsTranslate("Piano","谱面草稿"); anchors.centerIn: parent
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
        id: saveDialog; title: qsTranslate("Piano","另存为新项目（不覆盖已有文件）"); fileMode: FileDialog.SaveFile
        defaultSuffix: "piano"; nameFilters: [qsTranslate("Piano","Piano 项目 (*.piano)")]
        onAccepted: workspace.saveAs(selectedFile.toString())
    }
    WorkspaceDialog {
        id: busyCloseDialog; objectName: "busyCloseDialog"
        lightTheme: win.supportedLight
        anchors.centerIn: parent; title: qsTranslate("Piano","任务尚未结束"); modal: true
        width: Math.min(440, win.width - 60); height: 165
        standardButtons: Dialog.Ok
        contentItem: Label {
            text: workspace.materialsController.state.running
                ? qsTranslate("Piano","转录仍在进行。请返回录音与转录页取消，或等待保存完成后关闭。")
                : qsTranslate("Piano","正在处理当前任务。请等待完成后再关闭，当前草稿会保留。")
            wrapMode: Text.Wrap
        }
        onAccepted: if (workspace.materialsController.state.running) win.page = "项目素材与转录"
    }
    WorkspaceDialog {
        onClosed: Qt.callLater(win.nextExternal)
        id: discardOpen; objectName: "discardOpen"; anchors.centerIn: parent; title: qsTranslate("Piano","草稿尚未另存"); modal: true
        lightTheme: win.supportedLight
        width: Math.min(470,win.width-40); height: 165
        standardButtons: Dialog.Discard | Dialog.Cancel
        contentItem: Label { wrapMode: Text.Wrap; text: qsTranslate("Piano","放弃当前草稿并打开其他项目？原工程不受影响。") }
        onDiscarded: { if (win.pendingOpen) workspace.openProject(win.pendingOpen); else openDialog.open() }
    }
    WorkspaceDialog {
        id: closeDialog; anchors.centerIn: parent; title: qsTranslate("Piano","草稿尚未另存"); modal: true
        lightTheme: win.supportedLight
        width: Math.min(470,win.width-40); height: 165
        standardButtons: Dialog.Discard | Dialog.Cancel
        contentItem: Label { wrapMode: Text.Wrap; text: qsTranslate("Piano","关闭将丢弃本次草稿。按取消可返回并另存。") }
        onDiscarded: { win.allowClose = true; win.close() }
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            visible: win.page !== "项目库"
            color: win.supportedLight ? "#f6f3ed" : "#252522"
            Layout.fillWidth: true; implicitHeight: 48
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 3
                Label { visible: win.supportedLight && win.width > 970; text: "Piano"; color: "#1d2723"; font.pixelSize: 20; font.bold: true; Layout.rightMargin: 10 }
                StudioButton { visible: win.supportedLight; text: qsTranslate("Piano","‹  项目库"); onClicked: win.page="项目库" }
                DeskButton { visible: !win.supportedLight; text: qsTranslate("Piano","‹  项目库"); onClicked: win.page="项目库" }
                Label {
                    text: s.projectTitle || qsTranslate("Piano","未打开项目"); elide: Text.ElideRight
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    color: win.supportedLight ? "#272c29" : "#eeeae1"
                }
                ComboBox {
                    id: compactNav
                    objectName: "workspaceCompactNav"
                    visible: win.width < 940
                    leftPadding: 10; rightPadding: 25
                    background: Rectangle {
                        radius: 7
                        color: win.supportedLight ? "#fbfaf6" : "#2c2b28"
                        border.width: compactNav.visualFocus ? 2 : 1
                        border.color: compactNav.visualFocus ? "#267869" : win.supportedLight ? "#c4cec3" : "#66746d"
                    }
                    contentItem: Text {
                        text: compactNav.displayText
                        color: win.supportedLight ? "#223630" : "#f2f1ea"
                        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
                        font.pixelSize: 14
                    }
                    indicator: Item {
                        width: 14; height: 9
                        x: compactNav.width-width-7; anchors.verticalCenter: parent.verticalCenter
                        Rectangle { x: 2; y: 4; width: 6; height: 1.25; rotation: 43; color: win.supportedLight ? "#465b52" : "#f2f1ea" }
                        Rectangle { x: 6; y: 4; width: 6; height: 1.25; rotation: -43; color: win.supportedLight ? "#465b52" : "#f2f1ea" }
                    }
                    readonly property var routes: ["项目素材与转录","编配台","编辑与核对","乐谱台","账号与设置"]
                    readonly property int routeIndex: Math.max(0,routes.indexOf(routes.includes(win.page) ? win.page : win.lastWorkspacePage))
                    model: ["素材","编配","校对","乐谱","设置"].map(key => qsTranslate("Piano",key))
                    currentIndex: routeIndex
                    onModelChanged: Qt.callLater(function() { currentIndex=Qt.binding(function(){return routeIndex}) })
                    displayText: win.toolsHome || win.toolsDetail ? qsTranslate("Piano","工作区") : model[routeIndex] || ""
                    Accessible.name: qsTranslate("Piano","工作区")
                    onActivated: index => win.page = routes[index]
                }
                Repeater {
                    model: win.width >= 940 ? ["素材","编配","校对","乐谱","设置"] : []
                    Item {
                        required property string modelData
                        required property int index
                        property string route: ["项目素材与转录","编配台","编辑与核对","乐谱台","账号与设置"][index]
                        implicitWidth: win.supportedLight ? light.implicitWidth : dark.implicitWidth
                        implicitHeight: 36
                        StudioButton { id: light; anchors.fill: parent; visible: win.supportedLight; text: qsTranslate("Piano",modelData); onClicked: win.page=parent.route }
                        Rectangle { visible: win.supportedLight && parent.route===win.page; anchors.bottom: parent.bottom; width: parent.width; height: 2; color:"#205448" }
                        DeskButton { id: dark; anchors.fill: parent; visible: !win.supportedLight; text: qsTranslate("Piano",modelData); selected: parent.route===win.page; onClicked: win.page=parent.route }
                    }
                }
                ToolButton {
                    id: toolsNav
                    objectName: "advancedWorkspaceTools"
                    text: qsTranslate("Piano","工具")
                    Accessible.selected: win.toolsHome || win.toolsDetail
                    onClicked: win.showTools()
                    implicitWidth: toolsLabel.implicitWidth + 20
                    implicitHeight: 35
                    contentItem: Label {
                        id: toolsLabel
                        text: toolsNav.text
                        color: win.toolsHome ? "#fff" : win.supportedLight ? "#20352f" : "#eeeae0"
                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                        font.weight: win.toolsHome || win.toolsDetail ? Font.DemiBold : Font.Medium
                    }
                    background: Rectangle {
                        radius: 3
                        color: win.toolsHome ? "#154d43" : win.toolsDetail || toolsNav.hovered ?
                               (win.supportedLight ? "#e1e5dd" : "#484842") : "transparent"
                        border.width: toolsNav.visualFocus ? 2 : 0
                        border.color: win.supportedLight ? "#12806e" : "#b6e9c8"
                    }
                }
                StudioButton { visible: win.supportedLight; text: s.dirty ? qsTranslate("Piano","另存项目 •") : qsTranslate("Piano","另存项目"); enabled: s.loaded && !s.busy; onClicked: saveDialog.open() }
                DeskButton { visible: !win.supportedLight; text: s.dirty ? qsTranslate("Piano","另存项目 •") : qsTranslate("Piano","另存项目"); enabled: s.loaded && !s.busy; onClicked: saveDialog.open() }
            }
        }
        ProjectHome {
            visible: win.page === "项目库"; Layout.fillWidth: true; Layout.fillHeight: true
            onOpenFile: oldPath => win.requestOpen(oldPath)
            onContinueProject: path => win.requestResult(path)
            onImportRecording: win.page = "项目素材与转录"
            onSettings: win.page = "账号与设置"
            onResume: win.page = win.lastWorkspacePage
        }
        ToolsHome {
            visible: win.toolsHome; Layout.fillWidth: true; Layout.fillHeight: true
            tools: win.advancedPages
            onOpenTool: route => { if (win.toolsHome && win.advancedPages.some(tool => tool.route === route)) win.page = route }
        }
        ArrangementDesk {
            visible: win.page === "编配台"; Layout.fillWidth: true; Layout.fillHeight: true
            onMore: { win.page = "候选对比"; studio.selectComparison(win.scoreCandidate) }
            onScores: win.page = "乐谱台"
            onCandidateChanged: (candidateId) => { if (win.page !== "乐谱台") win.scoreCandidate = candidateId }
            onServices: win.page = "Cover 联网服务"
        }
        ScoreDesk {
            visible: win.page === "乐谱台"; Layout.fillWidth: true; Layout.fillHeight: true
            onChooseCandidate: (candidate)=>win.scoreCandidate=candidate
            onOriginalScore: win.page="成品与乐谱"
            onReviewCopy: (target,candidate)=>{win.scoreCopyTarget=target; win.scoreCopyCandidate=candidate}
            candidateId: win.scoreCandidate
        }
        Rectangle {
            visible: !win.modern && (win.page === "编辑与核对" || studio.notation)
            Layout.fillWidth: true; implicitHeight: 48; color: win.restyledPage ? "#eeeae1" : "#202731"
            RowLayout {
                anchors.fill: parent; anchors.margins: 8; spacing: 8
                Label {
                    visible: win.page === "编辑与核对" && s.loaded
                    text: qsTranslate("Piano","编辑版本 · ") + s.draftVersion
                    color: win.correction ? "#36544a" : "#e2ece8"; elide: Text.ElideRight; Layout.fillWidth: true
                }
                Action { text: qsTranslate("Piano","撤销"); enabled: s.canUndo && !s.busy; onClicked: workspace.undo(); ToolTip.visible: hovered; ToolTip.text: qsTranslate("Piano","撤销 Ctrl+Z"); Accessible.name: qsTranslate("Piano","撤销") }
                Action { text: qsTranslate("Piano","重做"); enabled: s.canRedo && !s.busy; onClicked: workspace.redo(); ToolTip.visible: hovered; ToolTip.text: qsTranslate("Piano","重做 Ctrl+Y"); Accessible.name: qsTranslate("Piano","重做") }
                Item { Layout.fillWidth: true }
                Action {
                    objectName: "transportPlay"
                    text: s.playing ? qsTranslate("Piano","停止") : qsTranslate("Piano","播放"); accent: true
                    enabled: s.loaded && !s.busy && (s.playing || (studio.notation ? s.scoreCurrent :
                             s.source === "midi" ? s.count > 0 : s.audioReady))
                    onClicked: {
                        if (s.playing) workspace.stop()
                        else if (studio.notation) workspace.auditionScore()
                        else workspace.play()
                    }
                }
                Text { text: (workspace.position).toFixed(3) + " s"; color: win.restyledPage ? "#263b33" : "#eff7fa"; font.pixelSize: 18; font.family: "Consolas"; Layout.preferredWidth: 100 }
            }
        }
        Hint {
            visible: win.page === "编辑与核对" && !!s.coverExcerpt.candidate_id
            Layout.leftMargin: 16
            text: visible ? s.coverExcerpt.label + "   " + s.coverExcerpt.start.toFixed(2) + "–" + s.coverExcerpt.end.toFixed(2) + qsTranslate("Piano"," 秒   ·   ") + s.coverExcerpt.review : ""
        }
        Flow {
            Layout.fillWidth: true; Layout.rightMargin: 16; spacing: 6
            visible: win.correction && !!s.keyboardDraft.candidate_id
            enabled: !s.busy && !s.interacting
            Layout.leftMargin: 16
            Action { objectName: "keyboardListenOriginal"; text: qsTranslate("Piano","听本段原录音"); enabled: s.audioReady; onClicked: workspace.listenKeyboard(false, keyboardDetails.checked ? Number(listenFrom.text) : 0, false) }
            Action { objectName: "keyboardListenBeats"; visible: !!s.keyboardReview.beats; text: qsTranslate("Piano","听合奏＋节拍"); enabled: s.audioReady; onClicked: workspace.listenKeyboard(false, keyboardDetails.checked ? Number(listenFrom.text) : 0, true) }
            Action { text: qsTranslate("Piano","停止"); enabled: s.playing; onClicked: workspace.stop() }
            Action {
                objectName: "keyboardBeginReview"; visible: !s.keyboardReview.beats
                text: s.keyboardHasB ? qsTranslate("Piano","沿用 B 候选校对开头") : qsTranslate("Piano","按当前音频校对开头")
                accent: true; onClicked: workspace.editKeyboardMeter("begin", 0, 0)
            }
            Action { text: qsTranslate("Piano","更新谱面"); accent: true; visible: !!s.keyboardReview.beats && s.keyboardReview.bars?.length > 0 && !s.scoreCurrent; enabled: true; onClicked: workspace.generateFullDraft() }
            Action { text: qsTranslate("Piano","听谱面"); visible: s.scoreCurrent; onClicked: workspace.listenKeyboard(true, keyboardDetails.checked ? Number(listenFrom.text) : 0) }
            Action { text: qsTranslate("Piano","看谱"); visible: s.scoreCurrent; onClicked: coverPages.open() }
            Action {
                visible: !!s.keyboardReview.beats && !s.keyboardReview.bars?.length && !keyboardDetails.checked
                text: qsTranslate("Piano","拍点设置"); accent: true; onClicked: keyboardDetails.checked = true
            }
            Action { id: keyboardDetails; objectName: "keyboardAdvanced"; visible: !s.keyboardReview.beats || !!s.keyboardReview.bars?.length || checked; text: qsTranslate("Piano","高级选项") + (checked ? "  −" : "  +"); checkable: true }
        }
        Flow {
            visible: win.correction && !!s.keyboardDraft.candidate_id && keyboardDetails.checked
            enabled: !s.busy && !s.interacting
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 6
            Hint { text: qsTranslate("Piano","起点（秒）") }
            Field { id: listenFrom; placeholderText: s.keyboardReview.beats ? qsTranslate("Piano","段首") : "0"; width: 78; Accessible.name: qsTranslate("Piano","对听起点") }
            Action { text: qsTranslate("Piano","从选中音"); enabled: !!s.selected.id; onClicked: listenFrom.text = s.selected.start.toFixed(3) }
            Action { text: qsTranslate("Piano","更新谱面"); visible: !s.keyboardReview.beats; onClicked: workspace.generateFullDraft() }
            Action { text: qsTranslate("Piano","导出 MusicXML"); enabled: s.scoreCurrent; onClicked: coverXml.open() }
            Action { text: qsTranslate("Piano","导出 MIDI"); onClicked: coverMidi.open() }
        }
        KeyboardMeter {
            visible: win.correction && !!s.keyboardDraft.candidate_id && keyboardDetails.checked && !!s.keyboardReview.beats
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            enabled: !s.busy && !s.interacting
            lightTheme: true
            doc: s.keyboardReview
            matched: s.keyboardHasB
        }
        Hint {
            visible: win.page === "编辑与核对" && !!s.keyboardDraft.candidate_id
            Layout.leftMargin: 16
            text: visible ? s.keyboardDraft.label + " · " + (s.keyboardReview.beats ? s.keyboardReview.origin_label + qsTranslate("Piano"," · 第一拍、重音及段外待确认") : s.keyboardDraft.grid_source) + (s.scoreStale ? qsTranslate("Piano"," · 旧谱已过期，请更新谱面") : qsTranslate("Piano"," · 手别与时值待试奏")) : ""
        }
        Flow {
            Layout.fillWidth: true; Layout.rightMargin: 16; spacing: 6
            visible: win.page === "编辑与核对" && s.coverMelody
            enabled: !s.busy && !s.interacting
            Layout.leftMargin: 16
            Action { text: qsTranslate("Piano","听同段 Cover"); onClicked: { workspace.stop(); workspace.setSource("recording"); workspace.play() } }
            Action { objectName: "coverNotation"; text: qsTranslate("Piano","生成片段谱"); onClicked: workspace.generateFullDraft() }
            Action { text: qsTranslate("Piano","查看谱面"); enabled: s.scoreCurrent; onClicked: coverPages.open() }
            Action { text: qsTranslate("Piano","听谱面回放"); enabled: s.scoreCurrent; onClicked: workspace.auditionScore() }
            Action { text: qsTranslate("Piano","导出片段 MusicXML"); enabled: s.scoreCurrent; onClicked: coverXml.open() }
            Action { text: qsTranslate("Piano","导出旋律 MIDI"); onClicked: coverMidi.open() }
        }
        RowLayout {
            visible: !win.modern; Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.topMargin: 10; Layout.bottomMargin: 10; spacing: 10
                visible: win.page === "编辑与核对"
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: win.height < 620 ? 104 : 146; color: "#fdfaf3"; radius: 10
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: win.height < 620 ? 8 : 12; spacing: 7
                        RowLayout { visible: win.height >= 620; Heading { text: qsTranslate("Piano","项目轨道") } Item { Layout.fillWidth: true }  }
                        RowLayout {
                            Action { text: qsTranslate("Piano","原录音"); Layout.preferredWidth: Math.max(110,implicitWidth); active: s.source === "recording"; enabled: s.audioReady && !s.busy; onClicked: workspace.setSource("recording") }
                            Canvas {
                                id: waveform; Layout.fillWidth: true; Layout.fillHeight: true
                                onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
                                Connections { target: workspace; function onChanged() { waveform.requestPaint() } }
                                onPaint: {
                                    var c = getContext("2d"); c.reset(); c.fillStyle = "#eeeae1"; c.fillRect(0,0,width,height)
                                    if (!s.peaks.length) return
                                    c.strokeStyle = "#4e776c"; c.lineWidth = 1
                                    for (var i=0;i<s.peaks.length;i++) {
                                        var x = i * width/s.peaks.length, h = Math.max(1,s.peaks[i]*(height-6)/2)
                                        c.beginPath(); c.moveTo(x,height/2-h); c.lineTo(x,height/2+h); c.stroke()
                                    }
                                }
                                Hint { anchors.centerIn: parent; text: !s.loaded ? qsTranslate("Piano","等待打开项目") : !s.audioReady ? qsTranslate("Piano","波形未就绪") : "" }
                            }
                        }
                        RowLayout {
                            Action { text: qsTranslate("Piano","钢琴 MIDI"); Layout.preferredWidth: Math.max(110,implicitWidth); active: s.source === "midi"; enabled: s.loaded && !s.busy; onClicked: workspace.setSource("midi") }
                            Canvas {
                                id: overview; objectName: "overview"; Layout.fillWidth: true; Layout.fillHeight: true
                                onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
                                Connections { target: workspace; function onChanged() { overview.requestPaint() } function onNotesChanged() { overview.requestPaint() } }
                                onPaint: {
                                    var c = getContext("2d"); c.reset(); c.fillStyle = "#e9eee7"; c.fillRect(0,0,width,height)
                                    if (!s.loaded) return
                                    var notes = workspace.notes
                                    c.fillStyle = "#377b67"
                                    for (var i=0;i<notes.length;i++) {
                                        var n=notes[i]; c.fillRect(n.start/Math.max(.1,s.duration)*width,(s.high-n.pitch)/(s.high-s.low+1)*(height-4), Math.max(2,(n.end-n.start)/Math.max(.1,s.duration)*width),2)
                                    }
                                    // Interactive view range is rendered by ViewRange below.
                                }
                                ViewRange { lightTheme: true; anchors.fill: parent; bridge: workspace; state: s }
                                Rectangle { visible: s.playing; x: workspace.position/Math.max(.1,s.duration)*parent.width; width: 2; height: parent.height; color: "#62471e" }
                            }
                        }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true; color: "#fdfaf3"; radius: 10
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 10; spacing: 6
                        RowLayout {
                            Heading { text: qsTranslate("Piano","钢琴卷帘") }
                            Hint { text: (win.width >= 940 ? qsTranslate("Piano","视图 ") : "") + s.viewStart.toFixed(2) + "–" + s.viewEnd.toFixed(2) + " s"; font.pixelSize: 12 }
                            Item { Layout.fillWidth: true }
                            Action { text: "‹"; enabled: s.loaded; onClicked: workspace.pan(-.5); Accessible.name: qsTranslate("Piano","向前平移") }
                            Action { text: "›"; enabled: s.loaded; onClicked: workspace.pan(.5); Accessible.name: qsTranslate("Piano","向后平移") }
                            Action { text: "−"; enabled: s.loaded; onClicked: workspace.zoom(1.5); Accessible.name: qsTranslate("Piano","缩小") }
                            Action { text: "+"; enabled: s.loaded; onClicked: workspace.zoom(.67); Accessible.name: qsTranslate("Piano","放大") }
                            Action { text: qsTranslate("Piano","全曲"); enabled: s.loaded; onClicked: workspace.zoom(10000) }
                            Action { text: qsTranslate("Piano","音域"); enabled: s.loaded; onClicked: workspace.pitchZoom(); ToolTip.visible: hovered; ToolTip.text: qsTranslate("Piano","切换全音域 / 两个八度；PageUp、PageDown 移动音域") }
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
                            Rectangle { anchors.fill: parent; color: "#fbf8f0"; border.color: roll.activeFocus ? win.mint : "#bcc8bd" }
                            Canvas {
                                id: grid; anchors.fill: parent
                                onWidthChanged: requestPaint(); onHeightChanged: requestPaint()
                                Connections { target: workspace; function onChanged() { grid.requestPaint() } }
                                onPaint: {
                                    var c=getContext("2d"); c.reset(); c.font="12px 'Microsoft YaHei UI'"
                                    for(var p=s.low;p<=s.high;p++) {
                                        var y=26+(s.high-p)*roll.rowHeight
                                        var black=[1,3,6,8,10].indexOf(p%12)>=0
                                        c.fillStyle=black?"#e8eee6":"#f5f6ef"; c.fillRect(roll.keysWidth,y,roll.laneWidth,roll.rowHeight-1)
                                        c.fillStyle=black?"#4c6359":"#e9e5db"; c.fillRect(0,y,roll.keysWidth-3,roll.rowHeight-1)
                                        if(p%12===0) { c.fillStyle="#30483e"; c.fillText("C"+(Math.floor(p/12)-1),5,y+Math.max(10,roll.rowHeight-2)) }
                                    }
                                    var step=Math.pow(10,Math.floor(Math.log(roll.span/5)/Math.LN10)); while(roll.span/step>8)step*=2
                                    for(var t=Math.ceil(s.viewStart/step)*step;t<=s.viewEnd;t+=step) {
                                        var x=roll.keysWidth+(t-s.viewStart)/roll.span*roll.laneWidth
                                        c.strokeStyle="#c3cec2"; c.beginPath();c.moveTo(x,26);c.lineTo(x,height);c.stroke()
                                        c.fillStyle="#3f5b50"; c.fillText(t.toFixed(step<1?1:0)+" s",x+3,17)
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
                                    color: chosen ? "#e1aa56" : win.mint; radius: 2
                                    border.color: "#62471e"; border.width: chosen ? 2 : 0
                                    Rectangle {
                                        visible: modelData.locked; width: 7; height: 6; color: "#f3eedc"; radius: 1; anchors.right: parent.right; anchors.rightMargin: 2; anchors.verticalCenter: parent.verticalCenter
                                        Rectangle { width: 5; height: 5; x: 1; y: -3; radius: 3; color: "transparent"; border.color: "#f3eedc" }
                                    }
                                    Rectangle {
                                        visible: !modelData.locked && shown.start>=s.viewStart && ((chosen && noteRect.shortNote) || (noteInput.hoveredNote.id===modelData.id && noteInput.edge==="left"))
                                        x: noteRect.shortNote ? -13 : 0; y: (parent.height-height)/2; width: noteRect.shortNote ? 8 : 5; height: noteRect.shortNote ? 10 : parent.height
                                        color: "#62471e"; border.color: "#62471e"; radius: 2
                                    }
                                    Rectangle {
                                        visible: !modelData.locked && shown.end<=s.viewEnd && ((chosen && noteRect.shortNote) || (noteInput.hoveredNote.id===modelData.id && noteInput.edge==="right"))
                                        x: noteRect.shortNote ? parent.width+5 : parent.width-5; y: (parent.height-height)/2; width: noteRect.shortNote ? 8 : 5; height: noteRect.shortNote ? 10 : parent.height
                                        color: "#62471e"; border.color: "#62471e"; radius: 2
                                    }
                                }
                            }
                            Rectangle {
                                visible: s.playing && workspace.position>=s.viewStart && workspace.position<=s.viewEnd
                                x: roll.keysWidth+(workspace.position-s.viewStart)/roll.span*roll.laneWidth; y: 23; width: 2; height: parent.height-23; color: "#225c4d"
                                Rectangle { width: 8; height: 8; rotation: 45; x: -3; color: "#225c4d" }
                            }
                            NoteInput {
                                id: noteInput; objectName: "noteInput"; anchors.fill: parent; z: 10
                                bridge: workspace; state: s; editor: roll
                                onChoose: function(candidates) { notePicker.candidates=candidates; notePicker.open() }
                            }
                            ColumnLayout {
                                z: 11
                                anchors.centerIn: parent; visible: !s.loaded || s.count===0; spacing: 12
                                Heading { text: s.loaded ? qsTranslate("Piano","项目中没有音符") : qsTranslate("Piano","从一段钢琴创意开始") }
                                Hint { text: s.loaded ? qsTranslate("Piano","原录音仍可试听。可在素材页重新转录。") : qsTranslate("Piano","打开已有 .piano 项目，原始素材将保持独立。") }
                                Action { text: qsTranslate("Piano","打开项目"); accent: true; enabled: !s.busy; onClicked: requestOpen() }
                            }
                        }
                        RowLayout {
                            Action { id: velocityToggle; text: (checked ? "− " : "+ ") + qsTranslate("Piano","力度"); checkable: true; checked: true }
                            Item { Layout.fillWidth: true }
                            Hint { text: s.count + qsTranslate("Piano"," 个音符") }
                        }
                        Item {
                            id: velocityLane; objectName: "velocityLane"
                            Layout.fillWidth: true; Layout.preferredHeight: velocityToggle.checked ? (win.height < 620 ? 38 : 70) : 0; clip: true
                            Behavior on Layout.preferredHeight { NumberAnimation { duration: s.reducedMotion ? 0 : 140 } }
                            Rectangle { anchors.fill: parent; color: "#e8eee6" }
                            Text { text: "127"; color: win.muted; font.pixelSize: 11; x: 5; anchors.top: parent.top; anchors.topMargin: 3 }
                            Text { text: "0"; color: win.muted; font.pixelSize: 11; x: 5; anchors.bottom: parent.bottom; anchors.bottomMargin: 2 }
                            Repeater {
                                model: workspace.notes
                                delegate: Rectangle {
                                    required property var modelData
                                    property var shown: s.preview.id === modelData.id ? s.preview : modelData
                                    property bool chosen: s.selected.id===modelData.id
                                    x: roll.keysWidth+(shown.start-s.viewStart)/roll.span*roll.laneWidth
                                    width: chosen ? 6 : 4; height: shown.velocity/127*Math.max(1, velocityLane.height-8); y: velocityLane.height-height-3
                                    visible: shown.start>=s.viewStart && shown.start<s.viewEnd
                                    color: chosen ? "#e1aa56" : win.mint; z: chosen ? 2 : 1
                                    border.width: chosen ? 1 : 0; border.color: "#62471e"
                                    Rectangle { visible: chosen; x: -2; y: -3; width: 10; height: 6; color: "#62471e"; radius: 2 }
                                    Text { visible: chosen; text: shown.velocity; x: 8; y: -6; color: "#62471e"; font.pixelSize: 12 }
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
                Layout.preferredWidth: win.width < 940 ? 184 : win.width < 1200 ? 220 : 250; Layout.fillHeight: true; color: "#efebe2"
                ScrollView {
                    anchors.fill: parent; anchors.margins: 14; contentWidth: availableWidth; clip: true
                    ColumnLayout {
                        width: parent.width; spacing: 12
                        Heading { text: s.selected.id ? qsTranslate("Piano","音符 · ") + s.selectedName : qsTranslate("Piano","音符属性") }

                         Hint { visible: !s.selected.id || s.locked; text: s.locked ? qsTranslate("Piano","已保护 · 不可修改") : qsTranslate("Piano","选一个音符"); Layout.fillWidth: true }
                        ColumnLayout {
                            visible: !!s.selected.id; enabled: !s.busy && !s.locked; Layout.fillWidth: true; spacing: 8
                            Hint { text: qsTranslate("Piano","音高（MIDI 0–127）") }
                            Field { id: pitchField; objectName: "pitchField"; Layout.fillWidth: true; Accessible.name: qsTranslate("Piano","音高") }
                            Hint { text: qsTranslate("Piano","起点 / 秒") }
                            Field { id: startField; Layout.fillWidth: true; Accessible.name: qsTranslate("Piano","起点秒") }
                            Hint { text: qsTranslate("Piano","结束 / 秒") }
                            Field { id: endField; Layout.fillWidth: true; Accessible.name: qsTranslate("Piano","结束秒") }
                            Hint { text: qsTranslate("Piano","力度（1–127）") }
                            Item {
                                id: velocitySlider; objectName: "velocitySlider"; Layout.fillWidth: true; implicitHeight: 32
                                property real value: s.selected.velocity || 1
                                Rectangle { x: 8; width: parent.width-16; height: 4; y: 14; color: "#bac7bb"; radius: 2 }
                                Rectangle { x: 8; width: (parent.width-16)*(velocitySlider.value-1)/126; height: 4; y: 14; color: win.mint; radius: 2 }
                                Rectangle { x: 2+(parent.width-16)*(velocitySlider.value-1)/126; y: 8; width: 12; height: 16; radius: 4; color: "#154d43" }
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
                            Field { id: velocityField; Layout.fillWidth: true; Accessible.name: qsTranslate("Piano","力度") }
                            Action { objectName: "applyNoteChanges"; text: qsTranslate("Piano","应用修改"); accent: true; Layout.fillWidth: true
                                      visible: {
                                          const n = s.selected
                                          if (!n.id || s.locked || s.interacting) return false
                                          const fields=[pitchField.text,startField.text,endField.text,velocityField.text]
                                          if (fields.some(value=>!value.trim())) return false
                                          const [p,a,b,v]=fields.map(Number)
                                          if (!Number.isInteger(p) || p<0 || p>127 ||
                                              !Number.isInteger(v) || v<1 || v>127 ||
                                              !Number.isFinite(a) || !Number.isFinite(b) || a<0 || b<=a) return false
                                          return p!==n.pitch || v!==n.velocity || a!==Number(n.start.toFixed(4)) || b!==Number(n.end.toFixed(4))
                                      }
                                      onClicked: workspace.editSelected(pitchField.text,startField.text,endField.text,velocityField.text) }
                        }
                    }
                }
            }
            MaterialsPage {
                visible: win.page === "项目素材与转录"; Layout.fillWidth: true; Layout.fillHeight: true
                Layout.margins: win.width < 1200 ? 14 : 24; controller: workspace.materialsController; busy: s.busy; lightTheme: true
                onOpenResult: function(path) { win.requestResult(path) }
            }
            StudioPage {
                id: studio
                visible: !win.modern && win.page !== "编辑与核对" && win.page !== "项目素材与转录"
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: win.width < 1200 ? 14 : 24
                separateServices: true; toolName: win.activeToolName; page: win.page; session: s; bridge: workspace
                onScoreRequested: (candidateId) => { win.scoreCandidate=candidateId; win.page="乐谱台" }
                onEditRequested: win.page = "编辑与核对"
            }
        }
        Rectangle {
            visible: !!s.error; Layout.fillWidth: true; implicitHeight: errorRow.implicitHeight+18; color: "#502c2a"
            RowLayout {
                id: errorRow; anchors.fill: parent; anchors.margins: 9
                Text { text: qsTranslate("Piano","操作失败：") + s.error; color: "#ffe0d4"; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 14 }
                Action { text: qsTranslate("Piano","关闭提示"); onClicked: workspace.dismissError() }
            }
        }
        Rectangle {
            visible: (!win.restyledPage && win.page !== "项目库" && win.page !== "编配台") || s.busy; Layout.fillWidth: true; implicitHeight: 32; color: win.restyledPage ? "#eeeae1" : "#282824"
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14
                BusyIndicator { running: s.busy; visible: s.busy; implicitWidth: 24; implicitHeight: 24 }
                Text { text: s.busy ? s.task + qsTranslate("Piano"," · 处理中 ") + s.elapsed + qsTranslate("Piano"," 秒") : s.message; color: s.busy ? win.mint : "#b5c0ce"; Layout.fillWidth: true; elide: Text.ElideMiddle; font.pixelSize: 13 }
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
                Heading { text: qsTranslate("Piano","选择重叠音符") }
                Repeater {
                    model: notePicker.candidates
                    delegate: Action {
                        required property var modelData
                        width: 310
                        text: modelData.name+" · "+modelData.start.toFixed(3)+qsTranslate("Piano"," s · 力度 ")+modelData.velocity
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
            const state = workspace.state
            const returnToScore = win.page==="乐谱台" && workspace.isOpenProjectUrl(win.scoreCopyTarget)
                    && win.scoreCopyCandidate===state.duet.candidate
            const savedCandidate=win.scoreCopyCandidate
            win.scoreCopyTarget=""; win.scoreCopyCandidate=""
            win.scoreCandidate = returnToScore ? savedCandidate : ""
            listenFrom.text = "0"
            if (returnToScore) { Qt.callLater(function(){win.scoreCandidate=savedCandidate}); return }
            win.page = state.mixes.length ? "编配台" : state.trials.length ? "候选对比" : "编辑与核对"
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
