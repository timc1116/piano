import QtQuick
import QtQuick.Dialogs as Native
import QtQuick.Controls
import QtQuick.Layouts
import "StudioPages.js" as Catalog

ScrollView {
    id: root; objectName: "studioPage"
    required property string page
    required property var session
    required property var bridge
    signal editRequested()
    signal scoreRequested(string candidateId)
    function selectComparison(candidateId) { comparison.choose(candidateId) }
    property bool separateServices: false
    property string toolName: ""
    readonly property bool toolsTheme: toolName !== ""
    property int selected: 0
    readonly property var tabs: Catalog.pages[page] || []
    readonly property var visibleTabs: !separateServices ? tabs.map((_,i)=>i)
       : page === "成品与乐谱" ? [1,2]
       : page === "成品与导出" ? [0,1]
       : []
    function firstTab() {
        if (!separateServices) return 0
        if (page === "核对工具") return 3
        return page === "成品与乐谱" ? 2 : 0
    }
    readonly property var current: tabs[selected] || tabs[0] || {name:"", icon:"", action:"", rows:[]}
    readonly property bool midi: page === "成品与导出" && selected === 0
    readonly property bool notation: page === "成品与乐谱" && selected === 2
    readonly property bool phraseTab: page === "成品与乐谱" && selected === 1
    readonly property bool xml: page === "成品与导出" && selected === 1
    readonly property bool scoreTab: notation || xml
    readonly property int offset: session.scoreOffset || 0
    readonly property string pitchLabel: offset === 0 ? qsTranslate("Piano","原调（0）") :
        (offset > 0 ? qsTranslate("Piano","升 ") : qsTranslate("Piano","降 ")) + Math.abs(offset) + qsTranslate("Piano"," 个半音")
    property int scorePage: 0
    property bool guiding: false
    onSelectedChanged: guiding = false
    Connections {
        target: root.bridge
        function onProjectOpened() { root.guiding = false; coverConfirm.close() }
    }
    function revealControl(item, margin) {
        if (!item.visible) return
        item.forceActiveFocus()
        const view = root.contentItem
        const top = item.mapToItem(view.contentItem, 0, 0).y
        view.contentY = Math.max(0, Math.min(top - margin, view.contentHeight - view.height))
    }
    onNotationChanged: scorePage = 0
    WorkspaceDialog {
        id: coverConfirm
        objectName: "coverConfirmation"
        anchors.centerIn: parent; modal: true
        title: qsTranslate("Piano","确认上传和生成")
        width: Math.min(450, root.width-32)
        height: 225
        standardButtons: Dialog.Ok | Dialog.Cancel
        property string sourceName: ""
        property string projectLabel: ""
        contentItem: Label {
            wrapMode: Text.WordWrap
            text: qsTranslate("Piano","录音：%1\n接收方：www.suno-api.io\n标准 Cover 一次，最多 ¥0.60。不开启 Max Mode。").arg(coverConfirm.sourceName)
        }
        onAccepted: {
            if (root.session.coverName === sourceName && root.session.projectTitle === projectLabel
                    && root.session.coverOrderState === "new" && !root.session.dirty && !root.session.busy)
                root.bridge.runLocalCover(true)
        }
    }
    Native.FileDialog {
        id: xmlDialog; fileMode: Native.FileDialog.SaveFile; title: qsTranslate("Piano","导出钢琴谱到新文件")
        defaultSuffix: "musicxml"; nameFilters: ["MusicXML (*.musicxml)"]
        options: Native.FileDialog.DontConfirmOverwrite
        onAccepted: root.session.scoreDraft ? root.bridge.exportDraftXml(selectedFile.toString()) : root.bridge.exportMusicXml(selectedFile.toString())
    }
    Native.FileDialog {
        id: midiDialog; fileMode: Native.FileDialog.SaveFile; title: qsTranslate("Piano","导出 MIDI 到新文件")
        defaultSuffix: "mid"; nameFilters: ["MIDI (*.mid *.midi)"]
        options: Native.FileDialog.DontConfirmOverwrite
        onAccepted: root.bridge.exportMidi(selectedFile.toString())
    }
    readonly property bool appearance: page === "账号与设置" && selected === 0
    readonly property bool lightSettings: root.appearance && root.separateServices
    readonly property bool lightTheme: root.lightSettings || root.toolsTheme || root.page === "候选对比"
    readonly property color mint: root.lightTheme ? "#226f5e" : "#78ddc0"
    clip: true
    contentWidth: availableWidth
    onPageChanged: {
        selected = firstTab()
        coverConfirm.close()
        connectionDetails.checked = false
        if (contentItem) contentItem.contentY = 0
        reveal.restart()
    }
    NumberAnimation { id: reveal; target: body; property: "opacity"; from: 0.75; to: 1; duration: root.session.reducedMotion ? 0 : 130 }
    component Copy: Text {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        color: root.lightTheme ? "#4f625b" : "#aab9c9"; font.pixelSize: 14
    }
    component Card: Rectangle {
        color: root.lightTheme ? "#fdfaf3" : "#1c2631"; radius: root.lightTheme ? 5 : 10; border.color: root.lightTheme ? "#d8d9cf" : "#32404d"
        Layout.fillWidth: true
    }
    ColumnLayout {
        id: body; width: root.availableWidth; spacing: 16
        Copy { text: root.lightSettings ? qsTranslate("Piano","设置") : qsTranslate("Piano",root.toolName || root.page); color: root.lightTheme ? "#1e2724" : "#eef4f8"; font.pixelSize: 28; font.weight: Font.DemiBold }
        RowLayout {
            visible: root.page !== "候选对比" && root.page !== "Cover 联网服务" && root.visibleTabs.length > 1
            Layout.fillWidth: true; spacing: 6
            Repeater {
                model: root.visibleTabs
                Button {
                    id: tabButton
                    required property int modelData
                    readonly property int index: modelData
                    objectName: "studioTab" + index
                    text: qsTranslate("Piano",root.tabs[index]?.name || "")
                    Accessible.name: text
                    Accessible.role: Accessible.PageTab
                    Accessible.selected: index === root.selected
                    implicitHeight: 38; implicitWidth: contentItem.implicitWidth + 30
                    hoverEnabled: true
                    onClicked: root.selected = index
                    contentItem: Text { text: tabButton.text; color: tabButton.index === root.selected ? root.mint : root.lightTheme ? "#314e42" : "#bcc8d4"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.pixelSize: 15 }
                    background: Rectangle {
                        radius: 4; color: root.lightTheme ? (tabButton.index === root.selected || tabButton.hovered || tabButton.down ? "#e1e5dd" : "#fdfaf3") : tabButton.down ? "#36594f" : tabButton.index === root.selected ? "#243e3a" : tabButton.hovered ? "#2b3743" : "#202832"
                        border.color: tabButton.activeFocus ? root.mint : "transparent"
                        Rectangle { anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; width: parent.width-24; height: 2; visible: tabButton.index === root.selected; color: root.mint }
                    }
                }
            }
            Item { Layout.fillWidth: true }
        }
        ImportedMixes {
            id: comparison
            visible: root.page === "候选对比"
            Layout.fillWidth: true
            onScoreRequested: (candidateId) => root.scoreRequested(candidateId)
            bridge: root.bridge; session: root.session
            enabled: root.session.loaded && !root.session.busy
        }
        ColumnLayout {
            visible: root.separateServices ? root.page === "Cover 联网服务" : root.page === "候选对比"
            Layout.fillWidth: true
            enabled: !root.session.busy
            Copy { text: root.session.coverName || qsTranslate("Piano","当前录音未配置 Cover") }
            RowLayout {
                Button { enabled: !!root.session.coverName; objectName: "coverTestPreview"; text: qsTranslate("Piano","试听完整录音"); onClicked: root.bridge.previewCoverInput() }
                Button { text: qsTranslate("Piano","停止试听"); enabled: root.session.trialPlaying; onClicked: root.bridge.stop() }
                CheckBox { id: connectionDetails; text: qsTranslate("Piano","连接详情"); visible: root.separateServices }
            }
            ColumnLayout {
                visible: !root.separateServices || connectionDetails.checked
                Button { visible: root.separateServices; text: qsTranslate("Piano","在 Suno 授权只读核查"); enabled: !root.session.sunoCheckRunning; onClicked: root.bridge.checkSunoAccount() }
                Copy { visible: !!root.session.sunoStatus; text: root.session.sunoStatus || "" }
                Button { enabled: !!root.session.coverName; objectName: "coverTestBalance"; text: qsTranslate("Piano","查询测试账户余额"); onClicked: root.bridge.checkCoverBalance() }
                Copy { visible: !!root.session.coverBalance; text: root.session.coverBalance || "" }
            }
            Button {
                objectName: "coverTestRun"
                readonly property bool newOrder: root.session.coverOrderState === "new"
                enabled: !root.session.dirty && (newOrder || root.session.coverOrderState === "accepted")
                text: newOrder ? qsTranslate("Piano","生成 Cover…")
                    : root.session.coverOrderState === "unknown" ? qsTranslate("Piano","未收到可确认的扩写回执")
                    : root.session.coverOrderState === "rejected" ? qsTranslate("Piano","服务商已拒绝本次请求")
                    : root.session.coverReady ? qsTranslate("Piano","打开 ") + root.session.coverName + qsTranslate("Piano"," 候选") : qsTranslate("Piano","查询本次订单并取回候选")
                onClicked: {
                    if (!newOrder) { root.bridge.runLocalCover(false); return }
                    coverConfirm.sourceName = root.session.coverName
                    coverConfirm.projectLabel = root.session.projectTitle
                    coverConfirm.open()
                }
            }
            Copy {
                visible: root.session.coverOrderState === "unknown"
                text: qsTranslate("Piano","请先查服务商订单或扣费记录，不要重复提交。")
            }
            Button {
                visible: root.session.coverOrderState === "unknown" && !!root.session.projectCover?.supportReference
                text: qsTranslate("Piano","复制请求编号")
                onClicked: root.bridge.copyCoverSupportReference()
            }
        }
        PhraseTrial {
            visible: root.page === "候选对比" && comparison.advancedOpen && (root.session.trials || []).length > 0
            Layout.fillWidth: true
            bridge: root.bridge; session: root.session
        }
        Card {
            visible: root.page === "分析与报告" || root.page === "版本历史" || root.page === "核对工具" && root.selected === 3
            implicitHeight: facts.implicitHeight + 32
            RowLayout {
                id: facts; anchors.fill: parent; anchors.margins: 16; spacing: 18
                ColumnLayout {
                    Layout.fillWidth: true
                    Copy { text: qsTranslate("Piano","当前工程"); font.pixelSize: 12; color: root.mint }
                    Copy { text: root.session.title; font.pixelSize: 18; color: root.lightTheme ? "#1e2724" : "#eef4f8"; elide: Text.ElideMiddle; wrapMode: Text.NoWrap }
                }
                Copy { Layout.fillWidth: false; text: root.session.loaded ? root.session.count+qsTranslate("Piano"," 个音符   /   ")+root.session.duration.toFixed(2)+qsTranslate("Piano"," 秒") : qsTranslate("Piano","等待打开 .piano"); color: root.lightTheme ? "#435d53" : "#d2dee6" }
            }
        }
        Card {
            visible: root.page === "分析与报告" && root.selected === 0 && root.session.loaded
            implicitHeight: 118
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12
                Copy { text: qsTranslate("Piano","当前草稿 · 各音级音符数"); color: root.mint }
                RowLayout {
                    id: distribution; objectName: "pitchDistribution"
                    uniformCellSizes: true
                    readonly property var counts: {
                        var values = Array(12).fill(0)
                        if (visible) {
                            var notes = root.bridge.notes
                            for (var n of notes) values[n.pitch % 12]++
                        }
                        return values
                    }
                    readonly property int maximum: Math.max(1, Math.max.apply(null, counts))
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Repeater {
                        model: ["C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B"]
                        Column {
                            required property int index
                            required property string modelData
                            objectName: "pitchClass" + index
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
                            Layout.alignment: Qt.AlignBottom
                            Accessible.role: Accessible.StaticText
                            Accessible.name: modelData + "，" + distribution.counts[index] + qsTranslate("Piano"," 个音符")
                            Text { text: distribution.counts[parent.index]; color: root.lightTheme ? "#3c6053" : "#c4d5df"; font.pixelSize: 12 }
                            Rectangle { width: Math.max(0, parent.width-5); height: 32*distribution.counts[parent.index]/distribution.maximum; color: "#66bba5" }
                            Text { text: parent.modelData; color: root.lightTheme ? "#4f625b" : "#acbdca"; font.pixelSize: 12 }
                        }
                    }
                }
            }
        }
        Card {
            visible: root.page === "版本历史"
            implicitHeight: archive.implicitHeight + 28
            ColumnLayout {
                id: archive; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
                Copy { text: qsTranslate("Piano","打开时的工程版本"); color: root.mint }
                ComboBox {
                    Layout.fillWidth: true; model: root.bridge.archiveVersions; enabled: count > 0
                    displayText: count > 0 ? currentText : qsTranslate("Piano","等待打开工程")
                    Accessible.name: qsTranslate("Piano","浏览源工程的版本编号")
                }
            }
        }
        Card {
            visible: root.page !== "候选对比" && root.page !== "Cover 联网服务" &&
                (!root.separateServices || root.appearance || root.midi || root.scoreTab || root.phraseTab)
            implicitHeight: detail.implicitHeight + 40
            ColumnLayout {
                id: detail; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 20; spacing: 14
                RowLayout {
                    spacing: 12
                    Rectangle {
                        visible: !root.lightSettings; implicitWidth: 46; implicitHeight: 46; radius: 6; color: root.lightTheme ? "#e5ece1" : "#243c39"
                        Text { anchors.centerIn: parent; text: root.current.icon; font.family: "Segoe MDL2 Assets"; font.pixelSize: 23; color: root.mint; Accessible.ignored: true }
                    }
                    Copy { text: qsTranslate("Piano",root.current.name); color: root.lightTheme ? "#1e2724" : "#eef4f8"; font.pixelSize: 21; font.weight: Font.DemiBold }
                    Rectangle {
                        readonly property bool active: root.appearance || root.midi || (root.scoreTab && root.session.scoreCurrent)
                        visible: !root.phraseTab && (!root.separateServices || root.scoreTab)
                        implicitWidth: badge.implicitWidth+22; implicitHeight: 28; radius: 14; color: root.lightTheme ? (active ? "#e5ece1" : "#f3e8d1") : active ? "#253e35" : "#3c3429"
                        Text { id: badge; anchors.centerIn: parent; text: root.scoreTab ? (root.session.scoreStale ? qsTranslate("Piano","旧谱已过期") : root.session.scoreDraft ? qsTranslate("Piano","全曲草稿 · 待听审") : root.session.scoreCurrent ? qsTranslate("Piano","与草稿一致") : root.session.loaded && root.session.scoreIssue ? qsTranslate("Piano","待确认") : qsTranslate("Piano","未出谱")) : root.midi ? qsTranslate("Piano","当前草稿 · 全曲") : root.appearance ? qsTranslate("Piano","本地设置") : qsTranslate("Piano","新版未接通"); color: parent.active ? root.mint : root.lightTheme ? "#79562b" : "#f0cc92"; font.pixelSize: 13 }
                    }
                }
                ColumnLayout {
                    visible: root.appearance && root.separateServices
                    Label { text: qsTranslate("Piano","界面语言"); color: "#263b33" }
                    ComboBox {
                        objectName: "uiLanguage"; model: ["简体中文","繁體中文","English"]
                        Accessible.name: qsTranslate("Piano","界面语言")
                        currentIndex: ["zh_CN","zh_TW","en"].indexOf(root.bridge.language)
                        onActivated: index => root.bridge.setLanguage(["zh_CN","zh_TW","en"][index])
                    }
                }
                CreationInputs {
                    visible: !root.separateServices
                    Layout.fillWidth: true; page: root.page; topic: root.current.name
                    session: root.session; bridge: root.bridge
                }
                RowLayout {
                    visible: root.notation && root.session.loaded
                    enabled: !root.session.busy && !root.session.interacting
                    Button { objectName: "chooseFullScore"; text: qsTranslate("Piano","全曲双谱表"); checked: !root.session.localMode; onClicked: { root.guiding=false; root.scorePage=0; root.bridge.usePhrase(false) } }
                    Button { text: qsTranslate("Piano","局部单谱表"); checked: root.session.localMode; onClicked: { root.scorePage=0; root.bridge.usePhrase(true) } }
                }
                FullScoreReview {
                    lightTheme: root.toolsTheme
                    visible: root.notation && root.session.loaded && !root.session.localMode
                    Layout.fillWidth: true; session: root.session; bridge: root.bridge
                    onLocate: (item) => root.revealControl(item, 20)
                    onDraftRequested: { root.scorePage=0; root.bridge.generateFullDraft() }
                }
                PhraseReview {
                    id: review
                    lightTheme: root.toolsTheme
                    guided: root.guiding && root.notation && root.session.localMode
                    visible: root.phraseTab || guided; Layout.fillWidth: true
                    session: root.session; bridge: root.bridge
                    onLocate: (control) => root.revealControl(control, 56)
                    onPreviewRequested: {
                        root.guiding = false
                        root.selected = 2
                        root.scorePage = 0
                        root.bridge.generateScore()
                    }
                }
                Repeater {
                    model: root.separateServices ? [] : root.current.rows
                    ColumnLayout {
                        required property var modelData
                        readonly property var choices: Catalog.fields[modelData[0]] || []
                        Layout.fillWidth: true; spacing: 0
                        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.lightTheme ? "#d6dbd0" : "#32404c" }
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 12; spacing: 16
                            Text { text: qsTranslate("Piano",modelData[0]); Layout.preferredWidth: 112; color: root.lightTheme ? "#263b33" : "#e2e9ef"; font.pixelSize: 15 }
                            Copy { visible: choices.length === 0; text: qsTranslate("Piano",modelData[1]) }
                            RowLayout {
                                visible: choices.length > 0; spacing: 8
                                Repeater {
                                    model: choices
                                    Button {
                                        required property string modelData
                                        text: qsTranslate("Piano",modelData); enabled: false; implicitHeight: 29
                                        leftPadding: 10; rightPadding: 10
                                        Accessible.description: qsTranslate("Piano","新版未接通")
                                        contentItem: Text { text: parent.text; color: "#aab7c3"; font.pixelSize: 13; verticalAlignment: Text.AlignVCenter }
                                        background: Rectangle { radius: 4; color: "#17212b"; border.color: "#394754" }
                                    }
                                }
                            }
                            Item { visible: choices.length > 0; Layout.fillWidth: true }
                        }
                    }
                }
                Copy {
                    visible: root.scoreTab && !review.guided
                    text: (root.session.loaded ? root.session.title + "  ·  " + root.session.draftVersion + (root.session.dirty ? qsTranslate("Piano","（未另存）") : "") + "\n" : "") +
                          (root.session.localMode ? qsTranslate("Piano","局部单谱表　") + root.session.phraseBounds[0].toFixed(3) + " – " + root.session.phraseBounds[1].toFixed(3) + qsTranslate("Piano"," 秒\n") : "") +
                          (root.session.scoreIssue || (root.session.scoreCurrent ? root.session.scoreAlignment :
                            root.xml ? qsTranslate("Piano","请在「成品与乐谱 → 五线谱预览」生成当前草稿的谱面。") : root.session.localMode ? qsTranslate("Piano","可生成已确认的局部单谱表。") : qsTranslate("Piano","用当前草稿生成双谱表钢琴谱。"))) +
                          (root.session.loaded ? qsTranslate("Piano","\n演奏数据保留原样。谱面省略踏板线。") : "")
                }
                Copy {
                    visible: root.midi && (!root.session.loaded || root.session.interacting)
                    text: root.session.interacting ? qsTranslate("Piano","松开鼠标提交拖动，或按 Esc 取消。") : qsTranslate("Piano","请先打开工程。")
                }
                Button {
                    visible: root.midi && !!root.session.midiFolder
                    text: qsTranslate("Piano","打开所在文件夹")
                    onClicked: Qt.openUrlExternally(root.session.midiFolder)
                }
                Switch {
                    objectName: "motionPreference"
                    visible: root.appearance; text: qsTranslate("Piano","减少动画"); checked: root.session.reducedMotion
                    palette.windowText: root.lightSettings ? "#263b33" : "#e8edf4"
                    onToggled: root.bridge.reduceMotion(checked)
                }
                Button {
                    objectName: "plannedAction"
                    visible: (!root.separateServices || root.midi || root.xml || root.notation)
                          && qsTranslate("Piano",root.current.action).length > 0 && !review.guided
                    enabled: root.session.loaded && !root.session.busy && !root.session.interacting &&
                             (root.midi || (root.notation && (root.session.localMode || !root.session.scoreIssue)) || (root.xml && root.session.scoreCurrent))
                    onClicked: {
                        if (root.notation) {
                            root.scorePage = 0
                            if (root.session.localMode && root.session.scoreIssue) {
                                root.guiding = true
                                return
                            }
                            root.bridge.generateScore()
                            return
                        }
                        if (root.xml) {
                            const file = root.bridge.suggestedMusicXml().toString()
                            xmlDialog.currentFolder = file.substring(0, file.lastIndexOf("/") + 1)
                            xmlDialog.selectedFile = file
                            xmlDialog.open()
                            return
                        }
                        const target = root.bridge.suggestedMidi().toString()
                        midiDialog.currentFolder = target.substring(0, target.lastIndexOf("/") + 1)
                        midiDialog.selectedFile = target
                        midiDialog.open()
                    }
                    text: root.xml && root.session.scoreCurrent ? (root.session.scoreDraft ? qsTranslate("Piano","导出全曲草稿 MusicXML · ") : qsTranslate("Piano","导出 MusicXML · ")) + root.pitchLabel :
                          root.notation && !root.session.localMode ? qsTranslate("Piano","生成正式全曲谱") :
                          root.midi && root.session.busy && root.session.task === qsTranslate("Piano","导出 MIDI") ? qsTranslate("Piano","正在导出…") : qsTranslate("Piano",root.current.action)
                    Accessible.description: root.scoreTab ? (root.session.scoreIssue || qsTranslate("Piano",root.current.action)) : root.midi ? qsTranslate("Piano","导出当前全曲") : qsTranslate("Piano","新版未接通")
                    leftPadding: 16; rightPadding: 16; implicitHeight: 36
                    contentItem: Text { text: parent.text; color: root.lightTheme ? (parent.enabled ? "#fff" : "#5b5e58") : parent.enabled ? "#102921" : "#a3afba"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { color: root.lightTheme ? (parent.enabled ? "#154d43" : "#ebe8df") : parent.enabled ? root.mint : "#2a343e"; radius: 4; border.color: root.lightTheme ? "#c9d2c8" : "#41505c" }
                }
                RowLayout {
                    id: transposeRow
                    visible: root.notation && !review.guided && root.session.scoreCurrent
                    enabled: !root.session.busy && !root.session.interacting
                    spacing: 6
                    Button { text: qsTranslate("Piano","导出 MusicXML"); onClicked: xmlDialog.open() }
                    Label { text: qsTranslate("Piano","移调"); color: root.lightTheme ? "#1e2724" : "#eef4f8" }
                    Button { text: "−"; Accessible.name: qsTranslate("Piano","降一个半音"); onClicked: root.bridge.setScoreOffset(root.offset - 1) }
                    Label { text: root.pitchLabel; color: root.mint; horizontalAlignment: Text.AlignHCenter; Layout.minimumWidth: 85 }
                    Button { text: "＋"; Accessible.name: qsTranslate("Piano","升一个半音"); onClicked: root.bridge.setScoreOffset(root.offset + 1) }
                    Button { text: qsTranslate("Piano","还原"); enabled: root.offset !== 0; onClicked: root.bridge.setScoreOffset(0) }
                    Button { text: root.session.scorePlaying ? qsTranslate("Piano","停止试听") : qsTranslate("Piano","谱面试听"); onClicked: root.bridge.auditionScore() }
                }
                RowLayout {
                    visible: root.notation && root.session.scorePages.length > 1
                    Button { text: qsTranslate("Piano","上一页"); enabled: root.scorePage > 0; onClicked: root.scorePage-- }
                    Copy { text: (root.scorePage + 1) + " / " + root.session.scorePages.length }
                    Button { text: qsTranslate("Piano","下一页"); enabled: root.scorePage + 1 < root.session.scorePages.length; onClicked: root.scorePage++ }
                }
                Rectangle {
                    visible: root.notation && root.session.scoreCurrent
                    color: "white"
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    Layout.preferredHeight: sheet.sourceSize.width ? width * sheet.sourceSize.height / sheet.sourceSize.width : 0
                    Image {
                        id: sheet; objectName: "scorePreview"; anchors.fill: parent
                        source: root.notation ? root.session.scorePages[root.scorePage] || "" : ""
                        cache: false; fillMode: Image.PreserveAspectFit
                        onStatusChanged: if (status === Image.Ready && root.notation)
                            Qt.callLater(function() { if (sheet.visible) root.revealControl(transposeRow, 8) })
                    }
                }
            }
        }
        Card {
            visible: root.page === "版本历史" || root.page === "核对工具" && root.selected === 3
            implicitHeight: live.implicitHeight + 32
            ColumnLayout {
                id: live; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 16
                Copy { text: root.page === "版本历史" ? qsTranslate("Piano","本次编辑") : qsTranslate("Piano","当前选中音符"); color: root.mint }
                Copy { text: root.page === "版本历史" ? (root.session.loaded ? root.session.dirty ? qsTranslate("Piano","草稿待另存") : root.session.saved ? qsTranslate("Piano","已另存工程副本") : qsTranslate("Piano","已打开原工程") : qsTranslate("Piano","尚未打开工程")) : root.session.selectedName ? root.session.selectedName + "   ·   " + root.session.selected.start.toFixed(3) + qsTranslate("Piano"," 秒   ·   力度 ") + root.session.selected.velocity : qsTranslate("Piano","尚未选中音符") }
                RowLayout {
                    Button { visible: root.page === "版本历史"; text: qsTranslate("Piano","撤销"); enabled: root.session.canUndo && !root.session.busy; onClicked: root.bridge.undo() }
                    Button { visible: root.page === "版本历史"; text: qsTranslate("Piano","重做"); enabled: root.session.canRedo && !root.session.busy; onClicked: root.bridge.redo() }
                    StudioButton { visible: root.page === "核对工具"; marked: root.toolsTheme; text: qsTranslate("Piano","进入音符编辑"); onClicked: root.editRequested() }
                }
            }
        }
    }
}
