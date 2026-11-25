Option Explicit
Dim shell, fso, root, python, script, checkPython
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
python = root & "\.venv\Scripts\pythonw.exe"
script = root & "\scripts\run_workspace.py"
shell.CurrentDirectory = root
If fso.FileExists(root & "\.ui-runtime\installed-release") And shell.Environment("Process")("PIANO_ASSISTANT_DATA_ROOT") = "" Then
    shell.Environment("Process")("PIANO_ASSISTANT_DATA_ROOT") = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%\PianoAssistant")
End If
If WScript.Arguments.Count = 1 Then
    If WScript.Arguments(0) = "--check-runtime" Then
        checkPython = root & "\.venv\Scripts\python.exe"
        If Not fso.FileExists(checkPython) Or Not fso.FileExists(script) Then WScript.Quit 2
        WScript.Quit shell.Run(Chr(34) & checkPython & Chr(34) & " -B " & Chr(34) & script & Chr(34) & " --check-runtime", 0, True)
    End If
End If
If Not fso.FileExists(python) Or Not fso.FileExists(script) Or Not fso.FileExists(root & "\.ui-runtime\site-packages\PySide6\__init__.py") Then
    MsgBox "Piano Workspace is not fully installed. Run the packaged Install/Repair entry first.", 16, "Piano Workspace"
    WScript.Quit 2
End If
Dim cmd
cmd = Chr(34) & python & Chr(34) & " -B " & Chr(34) & script & Chr(34)
If WScript.Arguments.Count > 0 Then
    cmd = cmd & " " & Chr(34) & WScript.Arguments(0) & Chr(34)
End If
shell.Run cmd, 0, False
