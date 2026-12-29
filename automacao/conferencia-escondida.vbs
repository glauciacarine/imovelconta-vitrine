' Abre a conferencia da luz sem nenhuma janela (usado pelo Agendador de Tarefas).
Set shell = CreateObject("WScript.Shell")
pasta = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & pasta & "\conferencia-agendada.ps1"" -SePendente", 0, True
