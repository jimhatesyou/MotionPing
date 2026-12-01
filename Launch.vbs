Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
If Not fs.FileExists(folder & "\.venv\Scripts\pythonw.exe") Then
    MsgBox "Run Setup.cmd first.", 48, "MotionPing"
Else
    shell.Run Chr(34) & folder & "\.venv\Scripts\pythonw.exe" & Chr(34) & " " & Chr(34) & folder & "\app.py" & Chr(34), 0, False
End If
