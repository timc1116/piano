import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Dialogs as Native

Rectangle {
    id: desk
    color: "#f7f4ed"
    signal more()
    signal scores()
    signal candidateChanged(string candidateId)
    signal services()
    property var s: workspace.state
    property string chosen: ""
    property string role: "Piano"
    property real origin: 0
    property real cursor: 0
    property bool dragging: false
    property bool resumeDrag: false
    readonly property var mix: s.mixes.concat(s.continuations || []).find(r => r.id === chosen)
    readonly property bool bound: !!mix && chosen === s.duet.candidate && s.duet.schema !== "candidate-stems-v1"
    readonly property real total: mix ? mix.duration : (s.duration || 0)
    readonly property real rangeStart: bound ? s.duet.beats[0] : 0
    readonly property real rangeEnd: bound ? s.duet.beats[s.duet.beats.length-1] : total
    readonly property string audible: s.trackPlaying || ""
    readonly property bool ready: !s.busy && s.loaded && (bound ? !!s.trackPeaks.piano?.length && !!s.trackPeaks.violin?.length : !!mix || s.audioReady)
    readonly property string title: bound && !mix.coverVersion
        ? s.duet.title.split("·").pop().trim() : mix ? mix.label : qsTranslate("Piano","原琴")
    function candidateLabel(row) {
        return !row.coverVersion && row.id === s.duet.candidate
            ? s.duet.title.split("·").pop().trim() : row.label
    }
    readonly property bool narrow: width < 1050
    function stamp(seconds) {
        const t = Math.max(0, Math.floor(seconds || 0))
        return String(Math.floor(t/60)).padStart(2,"0")+":"+String(t%60).padStart(2,"0")
    }
    function name(key) {
        return ({"Piano":qsTranslate("Piano","钢琴"), "Violin":qsTranslate("Piano","小提琴"), "Ensemble":qsTranslate("Piano","合奏")})[key] || title
    }
    function choose(id, opening) {
        if (!opening && chosen === id) return
        if (!opening && audible) workspace.stop()
        chosen=id; role=bound ? "Piano" : id
        desk.candidateChanged(id)
        origin=rangeStart; cursor=rangeStart
    }
    function play(key, time) {
        if (!ready) return
        if (time < rangeStart || time >= rangeEnd) time=origin < rangeEnd ? origin : rangeStart
        role=key
        if (bound) workspace.reviewDuet(chosen,key,time)
        else workspace.listenMix(mix ? chosen : "",mix ? "mix":"original",time,rangeEnd)
    }
    function toggle() {
        if (audible) { cursor=workspace.position; workspace.stop() }
        else play(role,cursor)
    }
    function place(fraction) {
        cursor=rangeStart+Math.max(0,Math.min(1,fraction))*(rangeEnd-rangeStart)
        origin=cursor
    }
    Connections {
        target: workspace
        function onProjectOpened() { coverReview.close(); continuation.close(); direction.text = ""; Qt.callLater(function(){desk.choose(desk.s.duet.candidate || desk.s.mixes.find(r=>r.adopted)?.id || "original",true)}) }
        function onPositionChanged() { if (!desk.dragging && desk.audible) desk.cursor=workspace.position }
    }
    StemEditor { id: stems; onAdvanced: binding.open() }
    Native.FileDialog { id: binding; title: qsTranslate("Piano","关联分轨校对资料"); nameFilters: ["JSON (*.json)"]; onAccepted: workspace.bindDuet(desk.chosen,selectedFile.toString()) }
    Native.FileDialog {
        id: adopt; title: qsTranslate("Piano","另存采用版本"); fileMode: Native.FileDialog.SaveFile; defaultSuffix: "piano"; nameFilters: ["Piano (*.piano)"]
        onAccepted: {
            const r=desk.mix || desk.s.mixes.find(row=>row.adopted)
            if (r) workspace.mixFile(desk.mix ? "adopt":"restore",r.id,"",selectedFile.toString(),r.originalStart,r.originalEnd,r.mixStart,r.mixEnd)
        }
    }
    Native.FileDialog {
        id: saveContinuation; title: qsTranslate("Piano","另存续写测试副本")
        fileMode: Native.FileDialog.SaveFile; defaultSuffix: "piano"; nameFilters: ["Piano (*.piano)"]
        onAccepted: workspace.saveContinuation(desk.chosen,selectedFile.toString())
    }
    WorkspaceDialog {
        id: continuation; objectName: "continuationDialog"; lightTheme: true
        anchors.centerIn: parent; modal: true
        width: Math.min(500, desk.width - 32); height: Math.min(445, desk.height)
        title: qsTranslate("Piano","改写与扩写")
        standardButtons: Dialog.Close
        property int mode: 0
        readonly property bool cover: mode === 0
        readonly property var order: desk.s.projectCover
        function openForCursor(which) {
            mode = which
            open()
        }
        function coverStatus() {
            if (!order) return ""
            switch (order.state) {
            case "unknown": return qsTranslate("Piano","未收到可确认的扩写回执，无法取回结果。请先查服务商订单或扣费记录，不要重复提交。")
            case "rejected": return qsTranslate("Piano","服务商已拒绝本次请求")
            case "unsupported": return qsTranslate("Piano","扩写支持 WAV、MP3、M4A 原录音")
            case "too-short": return qsTranslate("Piano","扩写需要至少 20 秒的输入录音。")
            case "oversize": return qsTranslate("Piano","原录音超过本机 20 MiB 上传限制")
            case "excerpt": return qsTranslate("Piano","当前工程只使用原录音的一段；请先用要发送的完整音频新建项目。")
            case "other-project": return qsTranslate("Piano","同一录音已有其他项目的订单，不会重发。")
            }
            if (order.loadedResult) return qsTranslate("Piano","扩写候选已在当前工程")
            if (desk.s.dirty) return qsTranslate("Piano","请先另存并打开该副本，再扩写。")
            if (!order.key && !order.result) return qsTranslate("Piano","尚未配置 Suno API 凭据")
            if (order.state === "new" && !order.audio) return qsTranslate("Piano","请等原录音准备好。")
            return ""
        }
        contentItem: ColumnLayout {
            spacing: 7
            RowLayout {
                StudioButton { objectName: "coverMode"; text: qsTranslate("Piano","扩写"); marked: continuation.cover; onClicked: continuation.mode = 0 }
                StudioButton { objectName: "extendMode"; text: qsTranslate("Piano","改写"); marked: !continuation.cover; onClicked: continuation.mode = 1 }
            }
            Label {
                visible: continuation.cover; Layout.fillWidth: true; textFormat: Text.PlainText
                elide: Text.ElideMiddle
                text: qsTranslate("Piano","整段原录音：%1").arg(continuation.order?.recordingName || "")
            }
            Label {
                visible: continuation.cover && continuation.order?.state === "new"
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTranslate("Piano","基于整段录音扩写，时长不固定，原段也可能改变。")
            }
            Label {
                visible: !continuation.cover; Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTranslate("Piano","改写功能待设计，暂不可生成。")
            }
            TextArea {
                id: direction; objectName: "arrangementIntent"
                visible: continuation.cover && continuation.order?.state === "new"
                Layout.fillWidth: true; Layout.preferredHeight: 60; wrapMode: TextEdit.Wrap
                placeholderText: continuation.cover ? qsTranslate("Piano","描述想保留什么、后面怎么发展") : qsTranslate("Piano","描述下一段怎么发展")
            }
            Label {
                visible: continuation.cover && text !== ""; text: continuation.coverStatus()
                Layout.fillWidth: true; wrapMode: Text.Wrap
            }
            Label { text: desk.s.error || (!continuation.cover ? desk.s.continuationStatus : "") || ""; visible: text !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap }
            Flow {
                Layout.fillWidth: true; spacing: 6
                StudioButton {
                    objectName: "copyCoverSupportReference"
                    visible: continuation.cover && continuation.order?.state === "unknown" && !!continuation.order?.supportReference
                    text: qsTranslate("Piano","复制请求编号")
                    onClicked: workspace.copyCoverSupportReference()
                }
                StudioButton {
                    objectName: "reviewProjectCover"; marked: true
                    visible: continuation.cover && continuation.order?.state === "new" && !continuation.order.legacy
                    text: qsTranslate("Piano","核对扩写…")
                    enabled: !!continuation.order?.key && !!continuation.order?.audio && !desk.s.dirty && !desk.s.busy && direction.text.trim().length>0 && direction.text.trim().length<=1000
                    onClicked: {
                        const review = workspace.prepareProjectCover(direction.text)
                        if (review.token) { coverReview.summary = review; coverReview.open() }
                    }
                }
                StudioButton {
                    objectName: "recoverProjectCover"; marked: true
                    visible: continuation.cover && continuation.order?.state === "accepted" && !continuation.order.loadedResult
                    text: continuation.order?.result ? qsTranslate("Piano","打开扩写候选") : qsTranslate("Piano","取回已受理扩写")
                    enabled: !desk.s.busy && !desk.s.dirty && (!!continuation.order?.result || !!continuation.order?.key)
                    onClicked: { continuation.close(); workspace.recoverProjectCover() }
                }
                StudioButton {
                    visible: continuation.cover && !!continuation.order?.legacy && continuation.order?.state === "new"
                    text: qsTranslate("Piano","Cover 联网服务…"); onClicked: { continuation.close(); desk.services() }
                }
            }
        }
    }
    WorkspaceDialog {
        id: coverReview; objectName: "projectCoverReview"; lightTheme: true
        anchors.centerIn: parent; modal: true; width: Math.min(475, desk.width-32)
        height: Math.min(330,desk.height)
        title: qsTranslate("Piano","确认上传和生成")
        standardButtons: Dialog.Ok | Dialog.Cancel
        property var summary: ({})
        contentItem: ScrollView {
            clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: qsTranslate("Piano","原录音：%1（%2，%3 秒，%4 MiB）").arg(coverReview.summary.name || "").arg(coverReview.summary.format || "").arg(coverReview.summary.seconds || "").arg(coverReview.summary.size || "")
                }
                Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: qsTranslate("Piano","接收方：www.suno-api.io（第三方）。\n一次标准 Cover，单次最多 ¥0.60，不开 Max Mode。\n发送完整录音和你的扩写要求；不会上传工程。")
                }
                Label { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: coverReview.summary.prompt || "" }
            }
        }
        onAccepted: workspace.approveProjectCover(summary.token || "")
        onClosed: { workspace.cancelProjectCover(summary.token || ""); summary = ({}) }
    }
    component Ink: Label { color: "#1e2724"; font.pixelSize: 15 }
    component Clock: Label { color: "#e5e8e5"; font.family: "Consolas"; font.pixelSize: 14 }
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
            ColumnLayout {
                Layout.preferredWidth: desk.narrow ? 167 : 190; Layout.maximumWidth: Layout.preferredWidth
                Layout.fillHeight: true; spacing: 6
                Ink { text: qsTranslate("Piano","版本"); font.pixelSize: 21; font.bold: true; Layout.margins: 14 }
                ListView {
                    Layout.fillWidth: true; Layout.preferredHeight: Math.min(contentHeight, desk.height*0.43); clip: true
                    model: [{id:"original",label:qsTranslate("Piano","原琴"),adopted:!desk.s.mixes.some(r=>r.adopted)}].concat(desk.s.mixes, desk.s.continuations || [])
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        required property var modelData
                        readonly property string label: desk.candidateLabel(modelData)
                        objectName: "arrangementCandidate-"+modelData.id
                        width: ListView.view.width; height: 57
                        Accessible.name: label; Accessible.selected: desk.chosen === modelData.id
                        onClicked: desk.choose(modelData.id,false)
                        background: Rectangle {
                            color: desk.chosen === modelData.id ? "#e2e5de" : "transparent"
                            border.width: parent.visualFocus ? 2 : 0; border.color: "#176958"
                        }
                        contentItem: Column {
                            spacing: 3
                            Ink { text: parent.parent.label; width: parent.width; elide: Text.ElideRight; font.bold: true }
                            Ink { font.pixelSize: 13; text: [desk.chosen===modelData.id ? qsTranslate("Piano","已选中") : "",modelData.adopted ? "✓ "+qsTranslate("Piano","已采用") : ""].filter(Boolean).join("  ") }
                        }
                    }
                }
                StudioButton { Layout.alignment: Qt.AlignHCenter; outline: true; visible: !desk.mix?.continuation; text: qsTranslate("Piano","采用此版本"); enabled: !desk.s.busy && !desk.s.dirty && (desk.mix ? !desk.mix.adopted : desk.s.mixes.some(r=>r.adopted)); onClicked: adopt.open() }
                StudioButton { Layout.alignment: Qt.AlignHCenter; visible: !!desk.mix?.continuation; enabled: !desk.s.busy && !desk.s.dirty; text: qsTranslate("Piano","另存测试副本"); onClicked: saveContinuation.open() }
                Item { Layout.fillHeight: true }
                StudioButton { objectName: "arrangementScore"; Layout.alignment: Qt.AlignHCenter
                    text: qsTranslate("Piano","查看乐谱"); enabled: desk.s.loaded && !desk.s.busy; onClicked: desk.scores() }
                StudioButton { Layout.alignment: Qt.AlignHCenter; text: qsTranslate("Piano","更多编配工具"); onClicked: desk.more() }
            }
            Rectangle { implicitWidth: 1; Layout.fillHeight: true; color: "#cfcfc7" }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
                RowLayout {
                    Layout.fillWidth: true; Layout.margins: 8
                    Ink { text: desk.title; font.pixelSize: 23; font.bold: true; Layout.fillWidth: true; elide: Text.ElideRight }
                    StudioButton { id: details; text: qsTranslate("Piano","候选详情"); onClicked: detailMenu.open()
                        Menu {
                            id: detailMenu; popupType: Popup.Item; y: details.height
                            MenuItem { text: qsTranslate("Piano","试听完整候选"); enabled: !!desk.mix && !desk.s.busy; onTriggered: workspace.listenMix(desk.chosen,"mix",0,desk.total) }
                            MenuItem { text: qsTranslate("Piano","听续写来源"); visible: !!desk.mix?.continuation; enabled: !desk.s.busy; onTriggered: {
                                const id = desk.mix.source.id
                                const base = desk.s.mixes.find(r => r.id === id)
                                if (base) workspace.listenMix(base.id, "mix", 0, base.duration)
                                else if (id.startsWith("original:")) workspace.listenMix("", "original", 0, desk.s.duration)
                            } }
                            MenuItem { text: qsTranslate("Piano","扩写"); onTriggered: continuation.openForCursor(0) }
                        }
                    }
                    StudioButton { objectName: "arrangementModes"; text: qsTranslate("Piano","改写与扩写"); outline: true; enabled: desk.s.loaded && !desk.s.busy; onClicked: continuation.openForCursor(0) }
                    StudioButton { text: qsTranslate("Piano","准备乐谱"); visible: !desk.mix?.continuation; enabled: !!desk.mix && !desk.s.busy && !desk.s.dirty; onClicked: desk.scores() }
                }
                Rectangle {
                    color: "#252729"; Layout.fillWidth: true; Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent; spacing: 0
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.margins: 12; spacing: 1
                            RowLayout { Layout.fillWidth: true; Clock { text: "00:00" } Item { Layout.fillWidth: true } Clock { text: desk.stamp(desk.total) } }
                            Item {
                                Layout.fillWidth: true; implicitHeight: 29
                                StudioWave { anchors.fill: parent; peaks: desk.mix ? desk.s.trackPeaks[desk.chosen] || [] : desk.s.peaks }
                                Rectangle {
                                    x: parent.width*desk.rangeStart/Math.max(.001,desk.total)
                                    width: parent.width*(desk.rangeEnd-desk.rangeStart)/Math.max(.001,desk.total)
                                    height: parent.height; color: "#285f655b"; border.color: "#bed1c8"
                                }
                            }
                            Clock { text: desk.stamp(desk.rangeStart)+" – "+desk.stamp(desk.rangeEnd); Layout.alignment: Qt.AlignHCenter }
                        }
                        Item {
                            id: grid; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                            readonly property int gutter: desk.narrow ? 88 : 113
                            readonly property real span: Math.max(.001,desk.rangeEnd-desk.rangeStart)
                            readonly property real tickStep: Math.max(1,Math.round(span/Math.max(2,Math.floor(laneWidth/90))))
                            readonly property real laneWidth: Math.max(1,width-gutter)
                            Repeater {
                                model: 1+Math.ceil(grid.span/grid.tickStep)
                                Item {
                                    required property int index
                                    readonly property real unit: grid.tickStep
                                    readonly property real t: Math.ceil(desk.rangeStart/unit)*unit+index*unit
                                    visible: t<=desk.rangeEnd
                                    x: grid.gutter+(t-desk.rangeStart)/grid.span*grid.laneWidth
                                    height: grid.height
                                    Rectangle { y: 42; width: 1; height: parent.height-y; color: "#424648" }
                                    Clock { text: desk.stamp(t); x: Math.max(-width/2,Math.min(-1,grid.width-parent.x-width)); y: 21 }
                                }
                            }
                            ColumnLayout {
                                anchors.fill: parent; anchors.topMargin: 43; spacing: 0
                                Repeater {
                                    model: desk.bound ? ["Piano","Violin"] : [desk.chosen]
                                    delegate: Item {
                                        required property string modelData
                                        Layout.fillWidth: true; Layout.fillHeight: true
                                        readonly property bool listening: desk.audible === modelData || desk.bound && desk.audible === "Ensemble"
                                        Rectangle { height: 1; width: parent.width; color: "#484b4a" }
                                        Column {
                                            x: 10; anchors.verticalCenter: parent.verticalCenter; spacing: 4
                                            Label { text: desk.name(modelData); color: "#f3f3eb"; font.pixelSize: 15; font.bold: true; width: grid.gutter-16; elide: Text.ElideRight }
                                            Label { visible: listening; text: "♪ "+qsTranslate("Piano","正在试听"); color: "#99dac3"; font.pixelSize: 13 }
                                        }
                                        StudioWave {
                                            x: grid.gutter; width: grid.laneWidth; height: parent.height
                                            peaks: modelData==="original" ? desk.s.peaks : desk.s.trackPeaks[desk.bound ? modelData.toLowerCase() : modelData] || []
                                            ink: listening ? "#92d8be" : "#a6a8a6"
                                            Behavior on ink { ColorAnimation { duration: desk.s.reducedMotion ? 0 : 140 } }
                                            opacity: peaks.length ? 1 : 0
                                            Behavior on opacity { NumberAnimation { duration: desk.s.reducedMotion ? 0 : 180 } }
                                        }
                                    }
                                }
                            }
                            Label {
                                visible: !desk.s.loaded || desk.bound && !desk.s.trackPeaks.piano?.length || desk.bound && !desk.s.trackPeaks.violin?.length
                                anchors.centerIn: parent; width: parent.width-36
                                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: "#e4e7dc"
                                text: !desk.s.loaded ? qsTranslate("Piano","等待打开项目") : desk.s.busy ? qsTranslate("Piano","读取录音波形") : qsTranslate("Piano","轨道不可用，请重新关联分轨。")
                            }
                            MouseArea {
                                x: grid.gutter; width: grid.laneWidth; height: parent.height; enabled: desk.ready
                                onPressed: function(e) { desk.dragging=true; desk.resumeDrag=!!desk.audible; if(desk.resumeDrag) workspace.stop(); desk.place(e.x/width) }
                                onPositionChanged: function(e) { if(pressed) desk.place(e.x/width) }
                                onReleased: { desk.dragging=false; if(desk.resumeDrag) desk.play(desk.role,desk.cursor) }
                                onCanceled: { desk.dragging=false; desk.resumeDrag=false }
                            }
                            Rectangle { id: playLine; width: 2; y: 19; height: parent.height-y; color: "#f7faf3"; x: grid.gutter+Math.max(0,Math.min(1,(desk.cursor-desk.rangeStart)/grid.span))*(grid.laneWidth-width) }
                            Rectangle {
                                x: Math.max(grid.gutter,Math.min(grid.width-width,playLine.x-width/2)); y: 0
                                width: marker.implicitWidth+10; height: 20; radius: 2; color: "#f1efe9"
                                Label { id: marker; anchors.centerIn: parent; text: desk.stamp(desk.cursor); color: "#242a26"; font.family: "Consolas"; font.pixelSize: 13 }
                            }
                        }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: "#c6cac1" }
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 8; spacing: desk.narrow ? 3 : 10
            StudioButton { text: "|◀"; tip: qsTranslate("Piano","返回共用起点"); enabled: desk.ready; onClicked: { if(desk.audible) desk.play(desk.role,desk.origin); desk.cursor=desk.origin } }
            StudioButton { objectName: "deskPlay"; text: desk.audible ? "Ⅱ" : "▶"; marked: true; tip: desk.audible ? qsTranslate("Piano","暂停") : qsTranslate("Piano","播放"); Accessible.name: tip; enabled: desk.ready; onClicked: desk.toggle() }
            Ink { text: desk.stamp(desk.cursor)+" / "+desk.stamp(desk.total); font.family: "Consolas"; font.pixelSize: desk.narrow ? 17 : 21 }
            Item { Layout.fillWidth: true }
            Repeater {
                model: desk.bound ? ["Piano","Violin","Ensemble"] : []
                StudioButton {
                    required property string modelData
                    objectName: "listen"+modelData; text: desk.name(modelData); marked: desk.audible===modelData
                    enabled: desk.ready; onClicked: desk.play(modelData,desk.origin)
                }
            }
            Ink { text: qsTranslate("Piano","共用起点") }
            TextField {
                id: start; Accessible.name: qsTranslate("Piano","共用起点"); Layout.preferredWidth: 68; color: "#22362e"; font.family: "Consolas"
                background: Rectangle { color:"#f8f6ef"; border.color: start.activeFocus ? "#196253" : "#acb2a9"; radius: 2 }
                text: desk.stamp(desk.origin); selectByMouse: true
                onEditingFinished: {
                    const pair=text.match(/^(\d+):([0-5]\d)$/)
                    if(pair && text!==desk.stamp(desk.origin)) {
                        desk.origin=Math.max(desk.rangeStart,Math.min(desk.rangeEnd-.001,Number(pair[1])*60+Number(pair[2])))
                        desk.cursor=desk.origin
                    }
                    text=Qt.binding(function(){return desk.stamp(desk.origin)})
                }
            }
        }
    }
}
