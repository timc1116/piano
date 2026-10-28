Option Explicit

Dim shell, files, root, pythonw, command
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
pythonw = files.BuildPath(root, ".venv\Scripts\pythonw.exe")

If Not files.FileExists(pythonw) Then
    MsgBox "The local Python environment is missing. Ask the maintainer to repair the installation.", 16, "Piano Assistant"
    WScript.Quit 1
End If

Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = root
command = Chr(34) & pythonw & Chr(34) & " -m piano_assistant review-ui"
shell.Run command, 0, False
