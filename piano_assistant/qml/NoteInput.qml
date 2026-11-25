import QtQuick
import QtQuick.Controls

MouseArea {
    id: input
    required property var bridge
    required property var state
    required property var editor
    property bool velocityMode: false
    property var hoveredNote: ({})
    property string edge: "move"
    property real downX: 0
    property real downY: 0
    property real secondsPerPixel: 0
    property real pitchPerPixel: 0
    property bool moved: false
    property bool started: false
    property var choices: []
    signal choose(var candidates)
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    preventStealing: true
    enabled: !state.busy
    cursorShape: hoveredNote.locked ? Qt.ForbiddenCursor : !hoveredNote.id ? Qt.ArrowCursor :
                 velocityMode ? Qt.SizeVerCursor : edge === "move" ? (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : Qt.SizeHorCursor

    function bounds(n) {
        var a=editor.keysWidth+(n.start-state.viewStart)/editor.span*editor.laneWidth
        var b=editor.keysWidth+(n.end-state.viewStart)/editor.span*editor.laneWidth
        var y=26+(state.high-n.pitch)*editor.rowHeight+editor.rowHeight/2
        return {a:a,b:Math.max(a+3,b),y:y}
    }
    function candidates(x,y) {
        var out=[], notes=bridge.notes
        if (x<editor.keysWidth || (!velocityMode && y<26)) return out
        for(var i=0;i<notes.length;i++) {
            var n=notes[i], b=bounds(n)
            if(velocityMode) {
                if(n.start>=state.viewStart && n.start<state.viewEnd && Math.abs(x-b.a-2)<=7 && y>=4 && y<=68) out.push(n)
            } else if(n.end>state.viewStart && n.start<state.viewEnd && n.pitch>=state.low && n.pitch<=state.high &&
                      Math.abs(y-b.y)<=Math.max(3,editor.rowHeight/2) && x>=b.a-2 && x<=b.b+2) out.push(n)
        }
        return out
    }
    function locate(x,y) {
        var n=state.selected
        // Short selected notes expose separate outside handles. Their visual width never changes timing.
        if(!velocityMode && n.id && !state.preview.id) {
            var b=bounds(n)
            if(b.b-b.a<28 && Math.abs(y-b.y)<=6) {
                if(n.start>=state.viewStart && Math.abs(x-(b.a-9))<=5) return {note:n,edge:"left"}
                if(n.end<=state.viewEnd && Math.abs(x-(b.b+9))<=5) return {note:n,edge:"right"}
            }
        }
        var list=candidates(x,y)
        if(!list.length) return {note:{},edge:"move"}
        var selected=list.filter(function(v){return v.id===state.selected.id})
        n=selected.length ? selected[0] : list[0]
        b=bounds(n)
        var e="move"
        if(!velocityMode && b.b-b.a>=28) {
            if(n.start>=state.viewStart && x-b.a<=6) e="left"
            else if(n.end<=state.viewEnd && b.b-x<=6) e="right"
        }
        return {note:n,edge:e}
    }
    onPositionChanged: function(mouse) {
        if(pressed && started) {
            if(!state.interacting) return
            if(!moved && Math.max(Math.abs(mouse.x-downX),Math.abs(mouse.y-downY))<3) return
            moved=true
            bridge.updateGesture((mouse.x-downX)*secondsPerPixel,
                                 (downY-mouse.y)*(velocityMode ? 127/58 : pitchPerPixel))
        } else {
            var h=locate(mouse.x,mouse.y); hoveredNote=h.note; edge=h.edge
        }
    }
    onExited: if(!pressed) hoveredNote=({})
    onPressed: function(mouse) {
        editor.forceActiveFocus()
        var h=locate(mouse.x,mouse.y), list=candidates(mouse.x,mouse.y)
        hoveredNote=h.note; edge=h.edge
        if(mouse.button===Qt.RightButton || (list.length>1 && !list.some(function(n){return n.id===state.selected.id}))) {
            if(list.length) choose(list)
            return
        }
        if(!h.note.id) { bridge.selectNote(""); return }
        bridge.selectNote(h.note.id)
        downX=mouse.x; downY=mouse.y; moved=false
        secondsPerPixel=editor.span/editor.laneWidth; pitchPerPixel=1/editor.rowHeight
        started=bridge.beginGesture(h.note.id,velocityMode ? "velocity" : edge)
    }
    onReleased: { if(started) bridge.commitGesture(); started=false }
    onCanceled: { bridge.cancelGesture(); started=false }
    ToolTip.visible: containsMouse && !pressed && !!hoveredNote.id
    ToolTip.delay: 500
    ToolTip.text: hoveredNote.locked ? qsTranslate("Piano","已保护，不能修改") : velocityMode ?
                 qsTranslate("Piano","上下拖动力度 · 重叠时右键选择音符") :
                 edge==="left" ? qsTranslate("Piano","拖动起点（结束不变）") : edge==="right" ? qsTranslate("Piano","拖动结束（起点不变）") :
                 qsTranslate("Piano","拖动位置 / 音高 · 短音选中后显示两端手柄 · 重叠时右键选择")
}
