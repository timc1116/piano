import QtQuick
import QtQuick.Controls

Dialog {
    id: dialog
    property bool lightTheme: false
    palette: WorkspacePalette { lightTheme: dialog.lightTheme }
    background: Rectangle {
        color: dialog.palette.window; radius: 8
        border.color: dialog.lightTheme ? "#c9d2c8" : "#526052"
    }
    // Qt caches the platform captions when it creates the standard buttons.
    onAboutToShow: {
        for (const [role, caption] of [
            [Dialog.Close, qsTranslate("Piano", "关闭")],
            [Dialog.Ok, qsTranslate("Piano", "确定")],
            [Dialog.Cancel, qsTranslate("Piano", "取消")],
            [Dialog.Discard, qsTranslate("Piano", "放弃")]
        ]) {
            const button = standardButton(role)
            if (button)
                button.text = caption
        }
    }
}
