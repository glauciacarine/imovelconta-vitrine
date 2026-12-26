' Abre a luz automatica sem nenhuma janela (usado pelo Agendador de Tarefas).
Set shell = CreateObject("WScript.Shell")
pasta = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & pasta & "\luz-agendada.ps1"" -Escondido", 0, False
