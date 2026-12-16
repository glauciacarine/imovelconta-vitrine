# Menu das automações das contas (luz e água) - aberto pelo atalho "ImovelConta - Contas".
# Não precisa do VS Code: acha o Python do projeto e abre o menu (menu_contas.py).

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$Host.UI.RawUI.WindowTitle = "ImovelConta - Contas"

$pasta = $PSScriptRoot
# O Python: o .venv desta pasta (outro computador) ou o do projeto ImovelConta ao lado
$python = Join-Path $pasta ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = Join-Path (Split-Path $pasta -Parent) "imovelconta\.venv\Scripts\python.exe"
}
Set-Location $pasta

if (-not (Test-Path $python)) {
    Write-Host "Não achei o Python das automações." -ForegroundColor Red
    Write-Host "Crie o .venv nesta pasta (veja 'Usar em outro computador' no LEIA-ME.md)"
    Write-Host "ou deixe a pasta 'imovelconta' (com o .venv) ao lado desta pasta."
    Read-Host "Aperte Enter para fechar"
    exit 1
}

# O menu é um programa só (menu_contas.py): pede a senha do ImovelConta uma vez e fica
# conectado enquanto a janela estiver aberta.
& $python "menu_contas.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "O menu fechou com erro (veja as mensagens acima)." -ForegroundColor Yellow
    Read-Host "Aperte Enter para fechar"
}
