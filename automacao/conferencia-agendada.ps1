# Conferência da luz dos dois últimos meses, sem janela (veja agendar-conferencia.ps1).
#   .\conferencia-agendada.ps1               confere agora
#   .\conferencia-agendada.ps1 -SePendente   só se a última data (14 ou 28) ainda não foi conferida
# Tudo vai para logs\conferencia-AAAA-MM.txt, e uma notificação do Windows mostra o resultado.
param([switch]$SePendente)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"

$pasta = $PSScriptRoot
$python = Join-Path $pasta ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = Join-Path (Split-Path $pasta -Parent) "imovelconta\.venv\Scripts\python.exe"
}
Set-Location $pasta

$logs = Join-Path $pasta "logs"
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$registro = Join-Path $logs ("conferencia-" + (Get-Date -Format "yyyy-MM") + ".txt")
$opcoes = @("conferencia_agendada.py")
if ($SePendente) { $opcoes += "--se-pendente" }
& $python $opcoes 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $registro -Append -Encoding utf8
