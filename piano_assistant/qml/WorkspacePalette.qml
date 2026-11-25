import QtQuick
Palette {
    property bool lightTheme: false
    window: lightTheme ? "#fdfaf3" : "#242e3b"
    windowText: lightTheme ? "#263b33" : "#e8edf4"
    text: windowText
    buttonText: windowText
    base: lightTheme ? "#fffcf6" : "#1a222e"
    button: lightTheme ? "#ede9df" : "#283642"
    brightText: lightTheme ? "#fff" : "#f4faf6"
    dark: lightTheme ? "#154d43" : "#263e38"
    mid: lightTheme ? "#9daea1" : "#364653"
    midlight: lightTheme ? "#e9eee5" : "#364d46"
    light: lightTheme ? "#e7ede3" : "#3b5048"
    highlight: lightTheme ? "#226f5e" : "#8bdfc4"
    highlightedText: lightTheme ? "#fff" : "#102a24"
    placeholderText: lightTheme ? "#53655c" : "#aebfcc"
    link: lightTheme ? "#226757" : "#a1ead4"
    disabled.windowText: lightTheme ? "#5b5e58" : "#aebac2"
    disabled.text: lightTheme ? "#5b5e58" : "#aebac2"
    disabled.buttonText: lightTheme ? "#5b5e58" : "#aebac2"
    disabled.brightText: lightTheme ? "#eee" : "#aebac2"
}
