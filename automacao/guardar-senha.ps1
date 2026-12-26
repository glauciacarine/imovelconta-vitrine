# Guarda a senha do ImovelConta no cofre do Windows, para a luz rodar sozinha.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$pasta = $PSScriptRoot
$python = Join-Path $pasta ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = Join-Path (Split-Path $pasta -Parent) "imovelconta\.venv\Scripts\python.exe"
}
Set-Location $pasta
& $python "guardar_senha.py"
Write-Host ""
Read-Host "Aperte Enter para fechar"
