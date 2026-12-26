# Luz do mês, sozinha: aberto pelo Agendador de Tarefas (veja agendar-luz.ps1).
# Faz o mesmo que a opção 1 do menu, para as contas do mês de hoje, sem perguntar nada.
#   .\luz-agendada.ps1              com janela (para rodar à mão e ver tudo)
#   .\luz-agendada.ps1 -Escondido   sem janela: tudo vai para logs\luz-AAAA-MM.txt e
#                                   uma notificação do Windows mostra o resultado
param([switch]$Escondido)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"

$pasta = $PSScriptRoot
$python = Join-Path $pasta ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = Join-Path (Split-Path $pasta -Parent) "imovelconta\.venv\Scripts\python.exe"
}
Set-Location $pasta

if ($Escondido) {
    $logs = Join-Path $pasta "logs"
    New-Item -ItemType Directory -Force -Path $logs | Out-Null
    $registro = Join-Path $logs ("luz-" + (Get-Date -Format "yyyy-MM") + ".txt")
    & $python "luz_agendada.py" "--escondido" 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $registro -Append -Encoding utf8
    exit
}

$Host.UI.RawUI.WindowTitle = "ImovelConta - Luz do mês (automático)"
& $python "luz_agendada.py" @args
Write-Host ""
Read-Host "Aperte Enter para fechar esta janela"
