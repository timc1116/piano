import QtQuick

Canvas {
    id: wave
    property var peaks: []
    property color ink: "#999c98"
    onPeaksChanged: requestPaint()
    onInkChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()
    onVisibleChanged: if (visible) requestPaint()
    onPaint: {
        const c = getContext("2d")
        c.clearRect(0, 0, width, height)
        if (!peaks || !peaks.length || width < 1) return
        const count = Math.min(peaks.length, Math.ceil(width))
        const amp = height * 0.32 / Math.max(.001, ...peaks)
        c.fillStyle = ink
        c.beginPath()
        for (let i=0; i<count; i++) {
            const x = i * width / Math.max(1, count-1)
            const y = height/2 - amp * peaks[Math.floor(i*peaks.length/count)]
            if (i === 0) c.moveTo(x, y); else c.lineTo(x, y)
        }
        for (let i=count-1; i>=0; i--)
            c.lineTo(i*width/Math.max(1,count-1), height/2 + amp*peaks[Math.floor(i*peaks.length/count)])
        c.closePath(); c.fill()
    }
}