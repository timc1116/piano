Option Explicit
Dim fs, shell, root, python, entry, cmd, result, data, report, arg
Set fs = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fs.GetParentFolderName(WScript.ScriptFullName)
python = fs.BuildPath(root, "Runtime\pythonw.exe")
entry = fs.BuildPath(root, "scripts\portable_workspace.py")
data = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%\PianoTeam")
shell.CurrentDirectory = root
If Not fs.FileExists(python) Or Not fs.FileExists(entry) Then
    MsgBox "Startup stopped: the bundled Python runtime or launcher is missing. Extract the entire Piano ZIP to a new folder, then double-click Open Piano.vbs there.", 16, "Piano"
    WScript.Quit 2
End If
cmd = Chr(34) & python & Chr(34) & " -I -B " & Chr(34) & entry & Chr(34)
For Each arg In WScript.Arguments
    If InStr(arg, Chr(34)) > 0 Then WScript.Quit 2
    cmd = cmd & " " & Chr(34) & arg & Chr(34)
Next
On Error Resume Next
result = shell.Run(cmd, 1, True)
If Err.Number <> 0 Then
    MsgBox "Windows could not start the bundled Python runtime. " & Err.Description & vbCrLf & "Extract the complete ZIP into a new folder and try again.", 16, "Piano"
    WScript.Quit 2
End If
On Error GoTo 0
If result <> 0 Then
    report = fs.BuildPath(data, "startup-error.txt")
    Dim message
    message = "Piano stopped during startup (exit " & result & "). Extract the complete ZIP to a fresh folder and try again."
    If fs.FileExists(report) Then
        Dim stream
        Set stream = fs.OpenTextFile(report, 1, False, -1)
        message = stream.ReadLine & vbCrLf & stream.ReadLine & vbCrLf & report
        stream.Close
    End If
    If WScript.Arguments.Count = 0 Then MsgBox message, 16, "Piano"
End If
WScript.Quit result

