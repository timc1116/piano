import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var session
    required property var bridge
    property bool lightTheme: false
    property int selected: 0
    property bool expanded: false
    property bool includeDone: false
    property bool editBeats: false
    property bool editNotes: false
    readonly property bool canConfirmGrid: !!current && !current.nativeGrid && !current.lockedGrid && (!current.gridOK || (editBeats && grid.text !== current.gridText))
    property string problem: ""
    readonly property var sections: session.fullSections || []
    readonly property var current: sections[selected] || null
    signal draftRequested()
    signal locate(Item item)
    spacing: 8
    enabled: session.loaded && !session.busy && !session.interacting
    component Caption: Text {
        Layout.fillWidth: true; color: panel.lightTheme ? "#435d53" : "#c7d4df"; wrapMode: Text.Wrap; font.pixelSize: 14
    }
    function fill() {
        grid.text = current ? current.gridText : ""
        fillNotes()
        problem = ""
    }
    function fillNotes() {
        lines.text = current ? current.notes.filter(n => includeDone || !n.handOK || !n.voiceOK).map(n =>
            n.id + "  " + (n.hand === "right" ? qsTranslate("Piano","右") : qsTranslate("Piano","左")) + "  " + n.voice +
            "    # " + n.start.toFixed(3) + "–" + n.end.toFixed(3) + qsTranslate("Piano"," 秒  MIDI ") + n.pitch +
            (n.role ? qsTranslate("Piano","  已核") + n.role : "") + (n.voiceOK ? qsTranslate("Piano","  声部已核") : "")).join("\n") : ""
    }
    function openSection(i) {
        selected = i
        expanded = true
        editBeats = false
        editNotes = false
        fill()
        Qt.callLater(function() { panel.locate(editor) })
    }
    function commit(action,value) {
        problem = bridge.editFullReview(selected,action,value)
        if (!problem) {
            fill()
            if (action === "confirmGrid") editBeats = false
            if (action === "notes" && !(current?.hands || current?.voices)) editNotes = false
        }
    }
    Connections {
        target: panel.bridge
        function onProjectOpened() { panel.selected=0; panel.expanded=false; panel.fill() }
    }
    property string reviewKey: session.draftVersion + "|" + JSON.stringify(current)
    onReviewKeyChanged: if (expanded) fill()
    RowLayout {
        visible: !!panel.current?.quickMeter
        Caption { text: qsTranslate("Piano","草稿拍号") }
        ComboBox {
            id: quickMeter; objectName: "originalDraftMeter"
            property var values: ["","3/4","4/4","6/4","6/8"]
            model: [qsTranslate("Piano","未确认"),"3/4","4/4","6/4","6/8"]
            currentIndex: Math.max(0, values.indexOf(panel.current?.draftMeter || ""))
            onActivated: i=>panel.commit("draftMeter",values[i])
        }
    }
    RowLayout {
        visible: !!panel.current?.quickMeter && panel.current?.draftMeter === "6/4"
        Caption { text: qsTranslate("Piano","草稿拍组") }
        ComboBox {
            objectName: "originalDraftGrouping"
            property var values: ["","3+3","2+2+2"]
            model: [qsTranslate("Piano","未确认"),"3+3","2+2+2"]
            currentIndex: Math.max(0, values.indexOf(panel.current?.draftGrouping || ""))
            onActivated: i=>panel.commit("draftGrouping",values[i])
        }
    }
    Caption {
        visible: panel.session.scoreCurrent && panel.session.scoreDraft
        text: (!panel.session.scorePages.length ? qsTranslate("Piano","草稿已生成，预览暂不可用。可导出 MusicXML。") + "\n" : "") + panel.session.scoreAlignment
    }
    Button { objectName: "fullDraft"; text: qsTranslate("Piano","预览全曲草稿"); onClicked: panel.draftRequested() }
    Caption { text: qsTranslate("Piano","分段听审") }
    Repeater {
        model: panel.sections.length
        Button {
            required property int index
            readonly property var part: panel.sections[index]
            Layout.fillWidth: true
            id: sectionButton
            contentItem: Text {
                text: sectionButton.text; font: sectionButton.font; color: sectionButton.palette.buttonText
                wrapMode: Text.Wrap; verticalAlignment: Text.AlignVCenter
            }
            objectName: "fullSection" + index
            text: part ? part.start.toFixed(3) + "–" + part.end.toFixed(3) + qsTranslate("Piano"," 秒　") + part.notes.length +
                  qsTranslate("Piano"," 音　") + (part.gridOK ? qsTranslate("Piano","节拍已核") : qsTranslate("Piano","待核拍点 / 拍号 / 小节线")) +
                  (part.hands ? qsTranslate("Piano","　手别待核 ") + part.hands : "") + (part.voices ? qsTranslate("Piano","　声部待核 ") + part.voices : "") : ""
            onClicked: panel.openSection(index)
        }
    }
    ColumnLayout {
        id: editor
        visible: panel.expanded && !!panel.current
        Layout.fillWidth: true
        Caption { color: panel.lightTheme ? "#226757" : "#80dbc4"; text: panel.current ? qsTranslate("Piano","听审 ") + panel.current.start.toFixed(3) + "–" + panel.current.end.toFixed(3) + qsTranslate("Piano"," 秒") : "" }
        Flow {
            Layout.fillWidth: true; spacing: 6
            Button { objectName: "fullListenOriginal"; enabled: panel.session.audioReady; text: qsTranslate("Piano","听本段原录音"); onClicked: panel.bridge.auditionFullSection(panel.selected,false,"") }
            Button { objectName: "fullListenBeats"; enabled: panel.session.audioReady; text: qsTranslate("Piano","听原录音＋当前拍点"); onClicked: panel.bridge.auditionFullSection(panel.selected,true,grid.text) }
            Button { text: qsTranslate("Piano","停止"); onClicked: panel.bridge.stop() }
            Button { text: qsTranslate("Piano","收起"); onClicked: panel.expanded=false }
        }
        Flow {
            Layout.fillWidth: true; spacing: 6
            StudioButton {
                objectName: "confirmVisibleBeats"
                visible: panel.canConfirmGrid && panel.lightTheme
                text: qsTranslate("Piano","确认本段拍点和小节线"); marked: true
                onClicked: panel.commit("confirmGrid",grid.text)
            }
            Button {
                visible: panel.canConfirmGrid && !panel.lightTheme
                text: qsTranslate("Piano","确认本段拍点和小节线")
                onClicked: panel.commit("confirmGrid",grid.text)
            }
            Button {
                objectName: "showBeatDetails"
                visible: !!panel.current && !panel.current.nativeGrid
                text: qsTranslate("Piano","拍点设置") + (panel.editBeats ? "  −" : "  +")
                onClicked: panel.editBeats = !panel.editBeats
            }
            Button {
                objectName: "showNoteDetails"
                visible: !!panel.current && !!(panel.current.hands || panel.current.voices || panel.current.notes.length)
                text: qsTranslate("Piano","本段手别与声部") + (panel.editNotes ? "  −" : "  +")
                onClicked: { panel.editNotes = !panel.editNotes; if (panel.editNotes) panel.fillNotes() }
            }
        }
        ColumnLayout {
            visible: panel.editBeats && !panel.current?.nativeGrid
            Layout.fillWidth: true
            Caption { visible: (panel.current?.fixedBeats.length || 0)>0; text: qsTranslate("Piano","本段已复用局部确认范围内的拍点与小节线。范围外的草稿仍需听审。") }
            Caption { text: qsTranslate("Piano","拍点用秒表示，以空格分开。在小节起点加拍号，如 1.245:3/4。初始等速 4/4 是比较用草稿；可增删或移动拍点，单独核对每段。") }
            TextArea {
                id: grid; readOnly: !!panel.current?.lockedGrid; objectName: "fullGridEditor"
                Layout.fillWidth: true; wrapMode: TextEdit.Wrap
                selectByMouse: true; Accessible.name: qsTranslate("Piano","本段拍点与小节起点")
            }
            Button {
                visible: !panel.current?.lockedGrid
                text: qsTranslate("Piano","保存拍点草稿"); onClicked: panel.commit("grid",grid.text)
            }
        }
        ColumnLayout {
            visible: panel.editNotes; Layout.fillWidth: true
            Caption { text: qsTranslate("Piano","逐行核对手别和声部。可编辑左 / 右与声部编号，或删除本次不确认的行。# 后是演奏时间、音高及已有确认。初始分手和编号均为草稿。") }
            CheckBox { text: qsTranslate("Piano","也显示已确认的音"); checked: panel.includeDone; onToggled: { panel.includeDone=checked; panel.fillNotes() } }
            ScrollView {
                Layout.fillWidth: true; Layout.preferredHeight: 150; clip: true
                TextArea { id: lines; objectName: "fullNotesEditor"; selectByMouse: true; wrapMode: TextEdit.NoWrap; Accessible.name: qsTranslate("Piano","本段手别与声部") }
            }
            Button { text: qsTranslate("Piano","批量确认所列音的手别与声部"); enabled: lines.text.trim().length>0; onClicked: panel.commit("notes",lines.text) }
        }
        Caption { visible: panel.problem.length>0; color: panel.lightTheme ? "#793f26" : "#ffbd98"; text: panel.problem }
    }

}
