import QtQuick
import QtQuick.Controls

Item {
    id: range
    required property var bridge
    required property var state
    property bool lightTheme: false
    property real leftX: range.state.viewStart/Math.max(.1,range.state.duration)*width
    property real rightX: range.state.viewEnd/Math.max(.1,range.state.duration)*width
    property bool narrow: rightX-leftX<28
    property real leftHandle: narrow ? Math.max(4,leftX-9) : leftX+2
    property real rightHandle: narrow ? Math.min(width-4,rightX+9) : rightX-2
    Rectangle {
        x: range.leftX; y: 1; width: Math.max(1,range.rightX-range.leftX); height: parent.height-2
        color: range.lightTheme ? "#203b8468" : "#1478ddc0"; border.color: range.lightTheme ? "#397969" : "#bdeddb"; border.width: 1
    }
    Rectangle { x: range.leftHandle-width/2; width: range.narrow ? 8 : 4; height: parent.height; color: mouse.edge==="left" && mouse.containsMouse ? (range.lightTheme ? "#986115" : "#fff2ce") : (range.lightTheme ? "#397969" : "#bdeddb") }
    Rectangle { x: range.rightHandle-width/2; width: range.narrow ? 8 : 4; height: parent.height; color: mouse.edge==="right" && mouse.containsMouse ? (range.lightTheme ? "#986115" : "#fff2ce") : (range.lightTheme ? "#397969" : "#bdeddb") }
    MouseArea {
        id: mouse; objectName: "rangeInput"; anchors.fill: parent; hoverEnabled: true; preventStealing: true
        enabled: !!range.state.loaded && !range.state.busy
        property string edge: ""
        property real down: 0
        property bool started: false
        property real scale: 1
        function locate(x) {
            if(range.narrow && Math.abs(x-(range.leftX+range.rightX)/2)<=3) return "move"
            var dl=Math.abs(x-range.leftHandle), dr=Math.abs(x-range.rightHandle)
            if(Math.min(dl,dr)<=7) return dl<=dr ? "left" : "right"
            return x>range.leftX && x<range.rightX ? "move" : ""
        }
        cursorShape: edge==="move" ? (pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : edge ? Qt.SizeHorCursor : Qt.ArrowCursor
        onPositionChanged: function(e) {
            if(pressed && started) bridge.updateRange((e.x-down)*scale)
            else edge=locate(e.x)
        }
        onPressed: function(e) { edge=locate(e.x); down=e.x; scale=Math.max(.1,range.state.duration)/width; started=edge ? bridge.beginRange(edge) : false }
        onReleased: { if(started) bridge.commitGesture(); started=false }
        onCanceled: { bridge.cancelGesture(); started=false }
        ToolTip.visible: containsMouse && !pressed
        ToolTip.delay: 500
        ToolTip.text: qsTranslate("Piano","视图范围：")+Number(range.state.viewStart || 0).toFixed(3)+"–"+Number(range.state.viewEnd || 0).toFixed(3)+qsTranslate("Piano"," 秒\n拖中间平移 / 两端缩放；仅改变显示，播放与另存仍为整曲")
    }
}
